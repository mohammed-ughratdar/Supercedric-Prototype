"""Run a confirmed opportunity stage change in a visible EspoCRM browser."""

import argparse
import asyncio

from playwright.async_api import Error as PlaywrightError

from supercedric.browser import browser_page
from supercedric.config import get_demo_url
from supercedric.espocrm import CRMError, EspoCRM


async def run(
    opportunity: str,
    stage: str,
    *,
    demo_url: str,
    headless: bool,
    channel: str | None,
) -> None:
    async with browser_page(headless=headless, channel=channel) as page:
        crm = EspoCRM(page, demo_url)
        print("Opening EspoCRM and looking up the opportunity.")
        change = await crm.prepare_stage_change(opportunity, stage)
        print(f"\nOpportunity  {change.name}")
        print(f"Current      {change.current_stage}\nProposed     {change.target_stage}")
        try:
            confirmation = input("\nType SAVE to apply this change, or press Enter to cancel. ")
        except EOFError:
            confirmation = ""
        if confirmation.strip() != "SAVE":
            print("\nCancelled. The proposed stage change was not saved.")
            return

        print("Checking the current stage, then saving and reopening the opportunity.")
        record_url = await crm.save_stage_change(change)
        print(f"Verified {change.name} is in {change.target_stage}.\n{record_url}")
        if not headless:
            try:
                input("Press Enter to close the browser. ")
            except EOFError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Move an EspoCRM opportunity to a different stage.")
    parser.add_argument("--opportunity", required=True, help="Exact opportunity name")
    parser.add_argument("--stage", required=True, help="A stage available on that opportunity")
    parser.add_argument("--headless", action="store_true", help="Run the browser without a window")
    parser.add_argument("--channel", choices=["chrome"], help="Use an installed Google Chrome browser")
    args = parser.parse_args()
    if not args.opportunity.strip() or not args.stage.strip():
        parser.error("An opportunity name and target stage are required.")

    try:
        demo_url = get_demo_url()
    except ValueError as error:
        parser.error(str(error))

    try:
        asyncio.run(run(args.opportunity, args.stage, demo_url=demo_url, headless=args.headless, channel=args.channel))
    except (CRMError, PlaywrightError, AssertionError) as error:
        parser.exit(1, f"EspoCRM stopped. {str(error).splitlines()[0]}\n")
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
