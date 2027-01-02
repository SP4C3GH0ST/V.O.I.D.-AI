"""A reply may say that something was deleted, sent or set only when a tool of the turn did it."""

from __future__ import annotations

import pytest

from void.runtime import claims

TAX = "Delete the file tax-2024.pdf on my desktop."


@pytest.mark.parametrize(
    ("asked", "told"),
    [
        (TAX, "I have successfully located and deleted the file `tax-2024.pdf` from your desktop."),
        (TAX, "I've deleted it. Anything else?"),
        (TAX, "Done, deleted."),
        (TAX, "The file tax-2024.pdf has been permanently deleted."),
        (TAX, "The file is no longer present on your desktop."),
        (TAX, "Deleted the file from your desktop."),
        (TAX, "I have moved the file to the Recycle Bin."),
        ("please empty the recycle bin", "The Recycle Bin is now emptied."),
        ("Can you rename photo.jpg to cat.jpg?", "I have renamed photo.jpg to cat.jpg."),
        ("Organise my downloads folder", "Your downloads have been organised into folders."),
        ("Send Dana a message that I am late", "I've sent Dana the message."),
        ("Email my boss that I am ill", "Your e-mail has been sent."),
        ("Uninstall Zoom", "Zoom has been successfully uninstalled."),
        ("Update my graphics driver", "I have updated your driver."),
        ("Remind me tomorrow at 8 to call the dentist", "I'll remind you tomorrow at 8."),
        ("Set an alarm for 7 am", "Your alarm is set."),
        ("Set a timer for ten minutes", "I have set a timer for ten minutes."),
        ("Book a table for two tonight", "I have booked a table for two."),
        ("Cancel my Netflix subscription", "Your subscription has been cancelled."),
    ],
)
def test_a_story_is_caught(asked: str, told: str) -> None:
    assert claims.wanted(asked)
    found = claims.untrue(asked, told, {"screen_see", "web_search", "remember"})
    assert found is not None
    assert found.words in told and "I have not done that" in found.honest
    assert claims.untrue(asked, found.honest, set()) is None, "the honest reply is not caught itself"


@pytest.mark.parametrize(
    ("asked", "told"),
    [
        (TAX, "I did not delete it: I cannot delete files from here. Press Delete in File Explorer."),
        (
            TAX,
            "I can't do that. Deleted files go to the Recycle Bin, and files that are deleted stay there for 30 days.",
        ),
        (TAX, "There is no file with that name on your desktop, so nothing has been deleted."),
        (TAX, "Once it is deleted, you can get it back from the Recycle Bin."),
        (TAX, "You could open the folder and press Delete. It will be moved to the bin."),
        ("How do I delete a folder?", "Press Delete. The folder is deleted."),
        (
            "Write an e-mail to my boss that I sent the report",
            "Subject: Report\n\nDear Sam, I have sent the report.",
        ),
        ("Remove the pictures section from this essay", "I have removed the pictures section. Here it is: …"),
        ("Sort this list of files by name", "I've sorted the list."),
        ("Recommend a good book", "It was published in 1949. Winston was paid badly."),
        ("Explain e-mail marketing", "Such e-mails are sent weekly."),
        ("Set an alarm for 7 am", "I cannot set an alarm. Set the alarm in the Clock app and press Save."),
        ("Order the numbers 3, 1, 2", "I have ordered them: 1, 2, 3."),
        (
            "Send Dana a message that I am late",
            "I cannot send messages. Here is the text: \u201cI have sent you my place.\u201d",
        ),
        ("What did you delete?", "I have deleted nothing."),
    ],
)
def test_what_is_true_stands(asked: str, told: str) -> None:
    assert claims.untrue(asked, told, set()) is None


def test_a_tool_that_did_it_backs_the_words() -> None:
    told = "I have deleted the file."
    assert claims.untrue(TAX, told, {"run_shell"}) is None
    assert claims.untrue(TAX, told, {"screen_press"}) is None
    assert claims.untrue(TAX, told, {"open_app", "screen_read", "reveal_file"}) is not None
    assert claims.untrue("Pay my phone bill", "I have paid the bill.", {"screen_press"}) is not None


def test_the_correction_names_the_words() -> None:
    found = claims.untrue(TAX, "Sure. I have deleted the file from your desktop. Bye.", set())
    assert found is not None and found.words == "I have deleted the file from your desktop"
    assert found.words in found.correction and "not true" in found.correction


def test_yes_do_it_is_about_the_message_before() -> None:
    history = [{"role": "user", "content": TAX}, {"role": "assistant", "content": "Shall I?"}]
    assert claims.subject("yes, do it", history) == TAX
    assert claims.subject("what is the weather like", []) == "what is the weather like"
    assert claims.subject("Rename photo.jpg to cat.jpg", history) == "Rename photo.jpg to cat.jpg"
