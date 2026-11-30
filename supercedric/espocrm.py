"""Read, prepare, and verify changes through the EspoCRM browser UI."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from difflib import SequenceMatcher
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator, Page, expect

CREATE_ROUTE = "Contact/create"
CONTACT_DETAIL_ROUTE = re.compile(r"#Contact/view/[A-Za-z0-9]+$")
OPPORTUNITY_DETAIL_ROUTE = re.compile(r"#Opportunity/view/[A-Za-z0-9]+$")
OPPORTUNITY_LINK = 'a[href^="#Opportunity/view/"]:not([data-action])'

_UNITS_AND_TEENS = (
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_NUMBER_VALUES = {word: value for value, word in enumerate(_UNITS_AND_TEENS)} | {
    word: value * 10 for value, word in enumerate(_TENS, start=2)
}
_NUMBER_WORD = re.compile(
    rf"\b(?:(?:{'|'.join(_TENS)})(?:[- ](?:{'|'.join(_UNITS_AND_TEENS[1:10])}))?|"
    rf"{'|'.join(_UNITS_AND_TEENS)})\b",
    re.IGNORECASE,
)


def _with_number_digits(name: str) -> str:
    def replace_number(match: re.Match[str]) -> str:
        words = re.split(r"[- ]", match.group().casefold())
        return str(sum(_NUMBER_VALUES[word] for word in words))

    return _NUMBER_WORD.sub(replace_number, name)


def _opportunity_words(name: str) -> list[str]:
    text = _with_number_digits(name.casefold().replace("&", " and "))
    text = re.sub(r"\ba[\s.-]+n[\s.-]+d\b", "and", text)
    text = re.sub(r"\b(?:hash|number)\s+(?=\d+\b)", "", text)
    return re.findall(r"[^\W_]+", text)


def _opportunity_queries(name: str, words: list[str]) -> list[str]:
    queries = [name, _with_number_digits(name)]
    if len(words) > 1 and words[-1].isdecimal():
        queries.append(f"{' '.join(words[:-1])} #{words[-1]}")
    if words:
        queries.append(" ".join(words[:2]))
    return list(dict.fromkeys(query.casefold() for query in queries))


class CRMError(Exception):
    """The workflow cannot proceed with the current CRM screen or draft."""


class OpportunityLookupError(CRMError):
    """The visible CRM results require a more specific opportunity name."""


class SaveUnverified(CRMError):
    """Save was attempted, but the resulting record could not be verified."""


class SaveInterrupted(CRMError):
    """A new turn interrupted the update before the Save click."""


@dataclass(frozen=True)
class ContactDraft:
    first_name: str
    last_name: str
    email: str | None = None
    account: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "first_name", self.first_name.strip())
        object.__setattr__(self, "last_name", self.last_name.strip())
        object.__setattr__(self, "email", (self.email or "").strip() or None)
        object.__setattr__(self, "account", (self.account or "").strip() or None)
        if not self.first_name or not self.last_name:
            raise ValueError("First and last name are required.")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


@dataclass(frozen=True)
class PreparedContact:
    draft: ContactDraft
    account_name: str | None


@dataclass(frozen=True)
class OpportunityStageChange:
    name: str
    record_url: str
    current_stage: str
    target_stage: str


@dataclass(frozen=True)
class Opportunity:
    name: str
    record_url: str
    stage: str


@dataclass(frozen=True)
class OpportunityLink:
    name: str
    href: str


def _similar_opportunities(words: list[str], candidates: list[OpportunityLink]) -> list[str]:
    query = " ".join(words)
    numbers = {word for word in words if word.isdecimal()}
    ranked = []
    for candidate in candidates:
        tokens = _opportunity_words(candidate.name)
        if not numbers.issubset(tokens):
            continue
        title = " ".join(tokens)
        score = SequenceMatcher(None, query, title).ratio()
        if query and (f" {query} " in f" {title} " or score >= 0.78):
            ranked.append((candidate.name, score))
    ranked.sort(key=lambda match: (-match[1], match[0].casefold()))
    return list(dict.fromkeys(name for name, _ in ranked))[:3]


class EspoCRM:
    def __init__(self, page: Page, demo_url: str) -> None:
        self.page = page
        self.demo_url = demo_url
        self.main = page.locator("#main")

    def _field(self, name: str) -> Locator:
        return self.main.locator(f'.field[data-name="{name}"]')

    async def open_contact_form(self) -> None:
        await self.page.goto(self.demo_url, wait_until="domcontentloaded")
        await self.page.locator('a.nav-link[href="#Contact"]').click()
        await self.main.get_by_text("Create Contact", exact=True).click()
        await self.page.wait_for_url(re.compile(rf"#{CREATE_ROUTE}$"))

    async def prepare_contact(self, draft: ContactDraft) -> PreparedContact:
        await self.main.get_by_placeholder("First Name", exact=True).fill(draft.first_name)
        await self.main.get_by_placeholder("Last Name", exact=True).fill(draft.last_name)
        email_input = self._field("emailAddress").locator('input[type="email"]')
        await email_input.fill(draft.email or "")
        if not await email_input.evaluate("element => element.validity.valid"):
            raise CRMError("The CRM form rejected the email address.")

        account_name = await self._select_account(draft.account) if draft.account else None
        prepared = PreparedContact(draft, account_name)
        await self._check_form(prepared)
        return prepared

    async def _select_account(self, name: str) -> str:
        await self._field("accounts").get_by_title("Select", exact=True).click()
        dialog = self.page.get_by_role("dialog")
        results = await self._search_records(dialog, name)

        exact_name = re.compile(rf"^\s*{re.escape(name)}\s*$", re.IGNORECASE)
        matches = results.get_by_role("link", name=exact_name)
        match_count = await matches.count()
        if match_count != 1:
            await dialog.get_by_role("button", name="Cancel", exact=True).click()
            if match_count == 0:
                raise CRMError(f"No exact account match for {name!r}.")
            raise CRMError(f"Multiple accounts match {name!r}. Choose a unique account name.")

        account_name = (await matches.inner_text()).strip()
        await matches.click()
        await dialog.wait_for(state="hidden")
        return account_name

    async def _check_form(self, prepared: PreparedContact) -> None:
        if urlsplit(self.page.url).fragment != CREATE_ROUTE:
            raise CRMError("EspoCRM is no longer on the Create Contact form.")

        draft = prepared.draft
        await expect(self.main.get_by_placeholder("First Name", exact=True)).to_have_value(draft.first_name)
        await expect(self.main.get_by_placeholder("Last Name", exact=True)).to_have_value(draft.last_name)
        await expect(self._field("emailAddress").locator('input[type="email"]')).to_have_value(draft.email or "")
        selected_accounts = self._field("accounts").locator(".link-container > *")
        await expect(selected_accounts).to_have_count(int(prepared.account_name is not None))
        if prepared.account_name:
            await expect(selected_accounts.get_by_text(prepared.account_name, exact=True)).to_be_visible()

    async def save_contact(self, prepared: PreparedContact) -> str:
        """Click Save once after the caller has confirmed the prepared draft."""
        await self._check_form(prepared)
        record_url = None
        try:
            await self.main.get_by_role("button", name="Save", exact=True).click()
            await self.page.wait_for_url(CONTACT_DETAIL_ROUTE)
            record_url = self.page.url
            await self.page.reload(wait_until="domcontentloaded")
            await self._verify_contact(prepared)
        except (PlaywrightError, AssertionError) as error:
            location = f" Check the contact page at {record_url}." if record_url else " Check the Contacts list for this draft."
            raise SaveUnverified(f"The Save outcome could not be verified.{location}") from error
        return record_url

    async def _verify_contact(self, prepared: PreparedContact) -> None:
        await expect(self.page).to_have_url(CONTACT_DETAIL_ROUTE)
        await expect(self._field("name")).to_have_text(prepared.draft.full_name)
        if prepared.draft.email:
            email = self._field("emailAddress").get_by_text(prepared.draft.email, exact=True)
            await expect(email).to_be_visible()
        if prepared.account_name:
            account = self._field("accounts").get_by_role("link", name=prepared.account_name, exact=True)
            await expect(account).to_be_visible()

    async def _search_records(self, area: Locator, name: str) -> Locator:
        results = area.locator(".list-container")
        first_section = results.locator(":scope > *").first
        previous_results = await first_section.element_handle()
        await area.get_by_role("searchbox").fill(name)
        await area.get_by_title("Search", exact=True).click()
        await self.page.wait_for_function("node => !node.isConnected", arg=previous_results)
        await first_section.wait_for()
        return results

    async def prepare_stage_change(self, opportunity: str, stage: str) -> OpportunityStageChange:
        target_stage = stage.strip()
        if not opportunity.strip() or not target_stage:
            raise ValueError("An opportunity name and target stage are required.")

        record = await self.current_opportunity()
        if record is None or record.name.casefold() != opportunity.strip().casefold():
            record = await self.find_opportunity(opportunity)
        if record.stage.casefold() == target_stage.casefold():
            raise CRMError(f"{record.name!r} is already in {record.stage}.")

        target_stage = await self._edit_stage(record.stage, target_stage)
        return OpportunityStageChange(record.name, record.record_url, record.stage, target_stage)

    async def revise_stage_change(self, previous: OpportunityStageChange, stage: str) -> OpportunityStageChange:
        if self.page.url == previous.record_url and await self._field("stage").locator(".selectize-input").is_visible():
            if previous.current_stage.casefold() == stage.casefold():
                await self.discard_stage_change(previous)
                raise CRMError(f"{previous.name!r} is already in {previous.current_stage}.")
            selected = await self._choose_stage(stage)
            return OpportunityStageChange(previous.name, previous.record_url, previous.current_stage, selected)
        return await self.prepare_stage_change(previous.name, stage)

    async def find_opportunity(self, opportunity: str) -> Opportunity:
        name = opportunity.strip()
        nav = self.page.locator('a.nav-link[href="#Opportunity"]')
        current = urlsplit(self.page.url)
        demo = urlsplit(self.demo_url)
        editing_stage = await self._field("stage").locator(".selectize-input").is_visible()
        if (current.scheme, current.netloc) != (demo.scheme, demo.netloc) or editing_stage or not await nav.is_visible():
            await self.page.goto(self.demo_url, wait_until="domcontentloaded", timeout=30_000)
        if urlsplit(self.page.url).fragment != "Opportunity":
            await nav.click()
            await self.page.wait_for_url(re.compile(r"#Opportunity$"))
        await self.main.get_by_role("searchbox").wait_for(timeout=25_000)
        words = _opportunity_words(name)
        candidates: dict[str, OpportunityLink] = {}
        for query in _opportunity_queries(name, words):
            matches = await self._search_opportunities(query)
            exact = [match for match in matches if match.name.casefold() == name.casefold()]
            if exact:
                return await self._open_matching_opportunity(name, exact)
            candidates.update((match.href, match) for match in matches)

        matches = [match for match in candidates.values() if _opportunity_words(match.name) == words]
        if matches:
            return await self._open_matching_opportunity(name, matches)

        suggestions = _similar_opportunities(words, list(candidates.values()))
        if not suggestions:
            keywords = sorted({word for word in words if word.isalpha() and len(word) >= 4}, key=lambda word: (-len(word), word))
            for keyword in keywords[:2]:
                matches = await self._search_opportunities(f"*{keyword}*")
                candidates.update((match.href, match) for match in matches)
            matches = [match for match in candidates.values() if _opportunity_words(match.name) == words]
            if matches:
                return await self._open_matching_opportunity(name, matches)
            suggestions = _similar_opportunities(words, list(candidates.values()))

        if suggestions:
            options = ", ".join(f"“{suggestion}”" for suggestion in suggestions)
            raise OpportunityLookupError(f"Possible opportunities for “{name}” are {options}. Say the full deal name.")
        raise OpportunityLookupError(f"I couldn’t find a close opportunity match for “{name}”. Say the full deal name or open the deal in EspoCRM.")

    async def _search_opportunities(self, query: str) -> list[OpportunityLink]:
        results = await self._search_records(self.main, query)
        rows = await results.locator(OPPORTUNITY_LINK).evaluate_all(
            "links => links.map(link => [link.innerText.trim(), link.getAttribute('href')])"
        )
        return [OpportunityLink(name, href) for name, href in rows if name and OPPORTUNITY_DETAIL_ROUTE.fullmatch(href)]

    async def _open_matching_opportunity(self, spoken_name: str, matches: list[OpportunityLink]) -> Opportunity:
        if len(matches) > 1:
            raise OpportunityLookupError(
                f"Multiple opportunities match {spoken_name!r}. Open the correct deal in EspoCRM or give its unique full name."
            )
        match = matches[0]
        link = self.main.locator(f'.list-container a[href="{match.href}"]:not([data-action])')
        if not await link.count():
            await self._search_opportunities(match.name)

        list_searchbox = await self.main.get_by_role("searchbox").element_handle()
        await link.click()
        await self.page.wait_for_url(OPPORTUNITY_DETAIL_ROUTE)
        await list_searchbox.wait_for_element_state("hidden")
        record_url = self.page.url
        await expect(self._field("name")).to_have_text(match.name)
        return await self._read_opportunity(record_url)

    async def current_opportunity(self) -> Opportunity | None:
        record_url = self.page.url
        if OPPORTUNITY_DETAIL_ROUTE.search(record_url) and await self._saved_stage().is_visible():
            return await self._read_opportunity(record_url)
        return None

    async def _read_opportunity(self, record_url: str) -> Opportunity:
        name = (await self._field("name").inner_text()).strip()
        current_stage = (await self._saved_stage().inner_text()).strip()
        return Opportunity(name, record_url, current_stage)

    async def discard_stage_change(self, change: OpportunityStageChange) -> None:
        if self.page.url == change.record_url:
            await self.page.reload(wait_until="domcontentloaded")
            await self._saved_stage().wait_for()

    def _saved_stage(self) -> Locator:
        return self._field("stage").locator(".label-state")

    async def _edit_stage(self, current_stage: str, target_stage: str) -> str:
        await self.main.get_by_role("button", name="Edit", exact=True).click()
        await expect(self._field("stage").locator(".selectize-input .item")).to_have_text(current_stage)
        return await self._choose_stage(target_stage)

    async def _choose_stage(self, target_stage: str) -> str:
        field = self._field("stage")
        selector = field.locator(".selectize-input")
        options = field.locator(".selectize-dropdown:visible [data-selectable]")
        if not await options.first.is_visible():
            await selector.click()
        await options.first.wait_for()

        exact_stage = re.compile(rf"^\s*{re.escape(target_stage)}\s*$", re.IGNORECASE)
        match = options.filter(has_text=exact_stage)
        if await match.count() != 1:
            available = ", ".join(await options.all_inner_texts())
            raise CRMError(f"Choose one of the available stages for this deal. Available stages are {available}.")

        label = (await match.inner_text()).strip()
        value = await match.get_attribute("data-value")
        if value is None:
            raise CRMError("EspoCRM did not identify the selected stage.")
        await match.click()
        await expect(field.locator('select[data-name="stage"]')).to_have_value(value)
        return label

    async def save_stage_change(self, change: OpportunityStageChange, *, can_save: Callable[[], bool] | None = None) -> str:
        """Apply a confirmed stage change and verify it on the original record."""
        if self.page.url != change.record_url:
            raise CRMError("The confirmed opportunity is no longer open.")

        await self.page.reload(wait_until="domcontentloaded")
        await expect(self._field("name")).to_have_text(change.name)
        actual_stage = (await self._saved_stage().inner_text()).strip()
        if actual_stage != change.current_stage:
            raise CRMError(f"The stage is now {actual_stage}. Review the change and confirm it again.")
        await self._edit_stage(actual_stage, change.target_stage)
        await expect(self.page).to_have_url(change.record_url)

        button = self.main.get_by_role("button", name="Save", exact=True)
        await button.wait_for()
        if can_save is not None and not can_save():
            raise SaveInterrupted()

        try:
            await button.click()
            await self._saved_stage().wait_for()
            await self.page.reload(wait_until="domcontentloaded")
            await expect(self.page).to_have_url(change.record_url)
            await expect(self._field("name")).to_have_text(change.name)
            await expect(self._saved_stage()).to_have_text(change.target_stage)
        except (PlaywrightError, AssertionError) as error:
            raise SaveUnverified(f"The stage update could not be verified. Check {change.record_url}.") from error
        return change.record_url
