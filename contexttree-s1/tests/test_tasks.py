"""S2R WP4/WP5: the task section ContextTree recognizes by itself, and what Read tasks offers (handoff Appendix A)."""
from __future__ import annotations

import unittest

from contexttree import guidance, tasks
from contexttree.tasks import Item, lists, section

A2 = """A rental car site has three fairly separate parts, so I would not build it in one go.

Proposed tasks:
1. Core rental flow: Define the vehicle catalogue, availability, and booking rules that everything else depends on.
2. Accounts and sign-in: Add registration, sign-in, and the customer profile. Depends on task 1 for the booking data model.
3. Frontend layout: Build the search, vehicle, and booking pages against the first two parts.

I would start with task 1. How would you like to proceed?"""
A2_ITEMS = (
    Item("Core rental flow", "Define the vehicle catalogue, availability, and booking rules that everything else "
                             "depends on."),
    Item("Accounts and sign-in", "Add registration, sign-in, and the customer profile. Depends on task 1 for the "
                                 "booking data model."),
    Item("Frontend layout", "Build the search, vehicle, and booking pages against the first two parts."),
)
A4 = """1. Define the core functionality of the rental car platform and its components.
   Dependencies: User authentication, backend service (e.g., API for payment and booking), and frontend layout.
2. Start with the user authentication and backend service integration.
   Dependencies: Authorization and API integration.
3. Build the frontend layout and ensure the backend service is fully integrated.
   Dependencies: HTML/CSS, frontend development, and backend setup.

Would you like help deciding which task to start with?"""
A4_ITEMS = (
    Item("Define the core functionality of the rental car platform and its components",
         "Dependencies: User authentication, backend service (e.g., API for payment and booking), and frontend "
         "layout."),
    Item("Start with the user authentication and backend service integration",
         "Dependencies: Authorization and API integration."),
    Item("Build the frontend layout and ensure the backend service is fully integrated",
         "Dependencies: HTML/CSS, frontend development, and backend setup."),
)


def numbered(n: int) -> str:
    return "\n".join(f"{i}. Task {i}: Do part {i} of the work." for i in range(1, n + 1))


# CW Appendix A.1 and A.2.
CW_A1 = """Proposed tasks:
1. Create a customer review system for the book store website.
2. Add a product catalogue with search.
3. Integrate a payment gateway."""
CW_A1_ITEMS = (Item("Create a customer review system for the book store website", ""),
               Item("Add a product catalogue with search", ""), Item("Integrate a payment gateway", ""))
CW_FIVE = ("Product catalogue", "Shopping cart", "Customer accounts", "Admin dashboard", "Payment gateway")
CW_FOUR = ("Product catalogue", "Shopping cart", "Customer accounts", "Order history")


class SectionTest(unittest.TestCase):
    def test_appendix_a2_gives_three_tasks_in_the_agents_words(self):
        parsed = section(A2)
        self.assertEqual((parsed.status, parsed.items), ("valid", A2_ITEMS))

    def test_the_valid_variations_of_appendix_a2(self):
        body = A2.split("Proposed tasks:\n", 1)[1]
        variations = {
            "markdown heading": A2.replace("Proposed tasks:", "## Proposed tasks"),
            "bold heading": A2.replace("Proposed tasks:", "**Proposed tasks:**"),
            "bold heading, colon outside": A2.replace("Proposed tasks:", "**Proposed tasks**:"),
            "any case, no colon": A2.replace("Proposed tasks:", "PROPOSED TASKS"),
            "bold titles and a dash": A2.replace("1. Core rental flow:", "1. **Core rental flow** \u2014").replace(
                "2. Accounts and sign-in:", "2. **Accounts and sign-in** \u2014").replace(
                "3. Frontend layout:", "3. **Frontend layout** \u2014"),
            "title alone on its first line": A2.replace("1. Core rental flow: ", "1. Core rental flow\n   ").replace(
                "2. Accounts and sign-in: ", "2. Accounts and sign-in\n   ").replace(
                "3. Frontend layout: ", "3. Frontend layout\n   "),
            "bulleted": A2.replace("1. ", "- ").replace("2. ", "- ").replace("3. ", "- "),
            "blank lines between items": A2.replace(".\n2.", ".\n\n2.").replace(".\n3.", ".\n\n3."),
        }
        for name, text in variations.items():
            with self.subTest(name):
                parsed = section(text)
                self.assertEqual(parsed.status, "valid", parsed.detail)
                self.assertEqual(parsed.items, A2_ITEMS)
        one = section("Done: the fix is in.\n\nProposed tasks:\n1. Log format: Use one log format in all modules.\n")
        self.assertEqual((one.status, one.items), ("valid", (Item("Log format", "Use one log format in all modules."),)),
                         "a single follow-up task at the end of an answer")
        self.assertIn(body.splitlines()[0], A2, "text before and after the section stays in the answer")

    def test_appendix_a3_yields_no_card_and_never_part_of_a_section(self):
        fenced = "Here is the format:\n\n```\nProposed tasks:\n" + numbered(2) + "\n```\n"
        quoted = "You wrote:\n\n> Proposed tasks:\n" + "\n".join("> " + line for line in numbered(2).splitlines())
        cases = {
            "a numbered explanation with no heading": ("none", "To reverse a list:\n1. Take the last element.\n"
                                                               "2. Append it to a new list.\n"),
            "inside a code block": ("none", fenced),
            "inside quoted text": ("none", quoted),
            "a paragraph instead of a list": ("invalid", "Proposed tasks:\nFirst the core flow, then accounts.\n"),
            "the words inside a sentence": ("none", "Here are my proposed tasks for the sprint: core flow, accounts."),
            "a placeholder": ("invalid", "Proposed tasks:\n1. <concise title>: <brief description>\n"),
            "eight items": ("invalid", "Proposed tasks:\n" + numbered(8)),
            "two task sections that differ": ("invalid", "Proposed tasks:\n" + numbered(2) + "\n\nProposed tasks:\n" +
                                              numbered(1)),
        }
        for name, (status, text) in cases.items():
            with self.subTest(name):
                parsed = section(text)
                self.assertEqual((parsed.status, parsed.items), (status, ()))
                self.assertTrue(parsed.detail.endswith("."), "one sentence says why")
        self.assertEqual(section(A2, shortened=True).status, "shortened")
        self.assertEqual(section(fenced).detail, tasks.HEADING_IN_CODE)
        self.assertEqual(section(quoted).detail, tasks.HEADING_QUOTED)

    def test_templates_and_limits(self):
        copied = "Proposed tasks:\n1. Concise title: Give each task a concise title and a brief description.\n"
        self.assertEqual(section(copied).status, "invalid", "the guidance's own wording in place of content")
        label = "Proposed tasks:\n1. Title: Description\n"
        self.assertEqual(section(label).status, "invalid", "bare field labels")
        code = "Proposed tasks:\n1. Booking form: Build the `<BookingForm>` component.\n"
        self.assertEqual(section(code).status, "valid", "angle brackets inside code are content")
        long_title = "Proposed tasks:\n1. " + "x" * 101 + ": d\n"
        self.assertEqual(section(long_title).status, "invalid")
        long_description = "Proposed tasks:\n1. t: " + "d" * (tasks.DESCRIPTION_LIMIT + 1) + "\n"
        self.assertEqual(section(long_description).status, "invalid")
        self.assertEqual(section("Proposed tasks:\n1. t\x1b[31m: d\n").status, "invalid")
        self.assertEqual(section("Proposed tasks:\n" + numbered(7)).status, "valid", "seven is the limit")
        self.assertFalse(tasks.is_template(A2_ITEMS[0]))

    def test_the_guidance_text_itself_is_never_a_section(self):
        self.assertEqual(section(guidance.TEXT).status, "none")
        self.assertEqual(section("Sure.\n\n" + guidance.TEXT).status, "none")

    def test_appendix_a4_has_no_automatic_cards(self):
        self.assertEqual(section(A4).status, "none")


class TitlesAndDuplicatesTest(unittest.TestCase):
    """CW Section 3.3 and Appendix A: tasks with a title alone, identical sections and items, sections that differ."""

    def test_appendix_a1_a_section_of_titles_alone(self):
        parsed = section(CW_A1)
        self.assertEqual((parsed.status, parsed.items), ("valid", CW_A1_ITEMS), "the title as written; nothing invented")
        mixed = section("Proposed tasks:\n1. Core rental flow\n2. Accounts: Add sign-in.\n")
        self.assertEqual(mixed.items, (Item("Core rental flow", ""), Item("Accounts", "Add sign-in.")))

    def test_a_title_is_still_required(self):
        for text in ("Proposed tasks:\n1.\n2. Accounts: Add sign-in.\n", "Proposed tasks:\n1. Title\n"):
            with self.subTest(text):
                parsed = section(text)
                self.assertEqual((parsed.status, parsed.items), ("invalid", ()))

    def test_identical_sections_count_as_one(self):
        again = ("\n\nTo repeat the plan:\n\n**PROPOSED TASKS**\n1.  create a customer review system for the book "
                 "store   website.\n2. Add a product catalogue with SEARCH.\n3. Integrate a payment gateway.\n")
        parsed = section(CW_A1 + again)
        self.assertEqual((parsed.status, parsed.items), ("valid", CW_A1_ITEMS), "the first one's words, once")
        [choice] = lists(CW_A1 + again)
        self.assertEqual((choice.items, choice.section), (CW_A1_ITEMS, True))
        self.assertTrue(choice.label.startswith("The task section (3 items)"))

    def test_identical_items_give_one_task(self):
        text = "Proposed tasks:\n1. Cart: Add a shopping cart.\n2. Search: Add search.\n3. cart:  add a SHOPPING cart.\n"
        expected = (Item("Cart", "Add a shopping cart."), Item("Search", "Add search."))
        self.assertEqual(section(text).items, expected)
        self.assertEqual(lists(text)[0].items, expected)
        many = "Proposed tasks:\n" + numbered(7) + "\n8. Task 1: Do part 1 of the work.\n"
        self.assertEqual((section(many).status, len(section(many).items)), ("valid", 7), "the limit counts tasks once")

    def test_sections_that_differ_give_no_task_and_are_offered_separately(self):
        five = "\n".join(f"{i}. {title}" for i, title in enumerate(CW_FIVE, 1))
        four = "\n".join(f"{i}. {title}" for i, title in enumerate(CW_FOUR, 1))
        text = f"Proposed tasks:\n{five}\n\nOr, more simply:\n\nProposed tasks:\n{four}\n"
        parsed = section(text)
        self.assertEqual((parsed.status, parsed.items, parsed.detail), ("invalid", (), tasks.DIFFERENT_SECTIONS))
        choices = lists(text)
        self.assertEqual([[i.title for i in c.items] for c in choices], [list(CW_FIVE), list(CW_FOUR)],
                         "never merged: each list once, as written")
        self.assertEqual([c.label.split(" (")[0] for c in choices], ["Task section 1", "Task section 2"])
        self.assertTrue(all(c.section for c in choices))

    def test_identical_plain_lists_are_offered_once(self):
        text = "Steps:\n1. Plan it.\n2. Build it.\n\nAgain:\n1. plan  it.\n2. Build it.\n"
        [choice] = lists(text)
        self.assertEqual([i.title for i in choice.items], ["Plan it", "Build it"])


class ReadTest(unittest.TestCase):
    def test_appendix_a4_reads_as_three_tasks(self):
        [choice] = lists(A4)
        self.assertEqual(choice.items, A4_ITEMS)
        self.assertFalse(choice.section)

    def test_appendix_a4_layout_variations(self):
        variations = {
            "dependencies as a nested bullet": A4.replace("   Dependencies:", "   - Dependencies:"),
            "bold titles": A4.replace("1. Define the core functionality of the rental car platform and its components.",
                                      "1. **Define the core functionality of the rental car platform and its "
                                      "components.**"),
            "bullets instead of numbers": A4.replace("1. ", "- ").replace("2. ", "- ").replace("3. ", "- "),
        }
        for name, text in variations.items():
            with self.subTest(name):
                [choice] = lists(text)
                self.assertEqual(choice.items, A4_ITEMS)
        same_line = A4.replace(".\n   Dependencies:", ": Dependencies:")
        [choice] = lists(same_line)
        self.assertEqual(choice.items[1], Item("Start with the user authentication and backend service integration",
                                               "Dependencies: Authorization and API integration."),
                         "the description on the same line after a colon")
        dash = A4.replace(".\n   Dependencies:", " - Dependencies:")
        self.assertEqual(lists(dash)[0].items[2].title,
                         "Build the frontend layout and ensure the backend service is fully integrated")

    def test_the_task_section_is_read_when_there_is_one(self):
        text = "Steps first:\n- one\n- two\n\n" + A2
        [choice] = lists(text)
        self.assertTrue(choice.section)
        self.assertEqual(choice.items, A2_ITEMS)

    def test_several_lists_are_offered_separately(self):
        text = "Options:\n- React\n- Vue\n\nPlan:\n1. Core flow: Booking rules.\n2. Accounts: Sign-in.\n"
        choices = lists(text)
        self.assertEqual([len(c.items) for c in choices], [2, 2])
        self.assertEqual(choices[0].items[0], Item("React", ""), "a single-line item is a title alone")
        self.assertTrue(all(not c.section for c in choices))

    def test_no_list_in_code_quotes_or_prose(self):
        self.assertEqual(lists("Just an answer, without any list."), [])
        self.assertEqual(lists("```\n1. a\n2. b\n```"), [])
        self.assertEqual(lists("> 1. a\n> 2. b"), [])

    def test_more_than_seven_items_are_all_offered(self):
        [choice] = lists(numbered(9))
        self.assertEqual(len(choice.items), 9, "the person chooses at most seven of them")

    def test_a_long_first_line_keeps_every_word(self):
        line = ("Set up the complete booking backend with availability search, pricing rules, payment integration "
                "and email confirmations for every reservation")
        [choice] = lists(f"1. {line}\n2. Short: Thing.\n")
        first = choice.items[0]
        self.assertLessEqual(len(first.title), tasks.TITLE_LIMIT)
        self.assertTrue(line.startswith(first.title))
        self.assertEqual(first.description, line, "the description is the whole item, so no text is lost")

    def test_a_shortened_answer_never_offers_an_item_that_may_be_cut(self):
        [choice] = lists(A4.rsplit("\n\n", 1)[0], shortened=True)
        self.assertEqual(choice.items, A4_ITEMS[:2])
        self.assertTrue(choice.note)
        [complete] = lists(A4, shortened=True)
        self.assertEqual(complete.items, A4_ITEMS, "a list followed by more text was kept in full")


if __name__ == "__main__":
    unittest.main()
