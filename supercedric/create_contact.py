"""Exercise the contact workflow locally with fictional data."""

import argparse
import asyncio

from playwright.async_api import Error as PlaywrightError

from supercedric.browser import browser_page
from supercedric.config import get_demo_url
from supercedric.espocrm import CRMError, ContactDraft, EspoCRM


async def run(draft: ContactDraft, *, demo_url: str, headless: bool, channel: str | None) -> None:
    async with browser_page(headless=headless, channel=channel) as page:
        crm = EspoCRM(page, demo_url)
        print("Opening the EspoCRM Contacts form.")
        await crm.open_contact_form()
        prepared = await crm.prepare_contact(draft)
        print(f"\nFirst name   {draft.first_name}\nLast name    {draft.last_name}")
        print(f"Email        {draft.email or '(none)'}\nAccount      {prepared.account_name or '(none)'}")
        try:
            confirmation = input("\nType SAVE to create this fictional contact, or press Enter to cancel. ")
        except EOFError:
            confirmation = ""
        if confirmation.strip() != "SAVE":
            print("\nCancelled. The contact form was left unsaved.")
            return

        print("Saving and reopening the contact to verify its fields.")
        record_url = await crm.save_contact(prepared)
        print(f"Verified {draft.full_name} in EspoCRM.\n{record_url}")
        if not headless:
            try:
                input("Press Enter to close the browser. ")
            except EOFError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a fictional contact on the public EspoCRM demo.")
    parser.add_argument("--first-name", required=True)
    parser.add_argument("--last-name", required=True)
    parser.add_argument("--email")
    parser.add_argument("--account", help="Exact name of an existing EspoCRM account")
    parser.add_argument("--headless", action="store_true", help="Run the browser without a window")
    parser.add_argument("--channel", choices=["chrome"], help="Use an installed Google Chrome browser")
    args = parser.parse_args()

    try:
        draft = ContactDraft(args.first_name, args.last_name, args.email, args.account)
        demo_url = get_demo_url()
    except ValueError as error:
        parser.error(str(error))

    try:
        asyncio.run(run(draft, demo_url=demo_url, headless=args.headless, channel=args.channel))
    except (CRMError, PlaywrightError, AssertionError) as error:
        parser.exit(1, f"EspoCRM stopped. {str(error).splitlines()[0]}\n")
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
