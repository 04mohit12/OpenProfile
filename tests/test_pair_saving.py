"""Sample Pair Manager, step 4: saving (section 2 of docs/design-pair-review.md).

The screen runs on the small page of tests/js/pair_review_page.js. Its files have a handle as in
Edge and Chrome, and can act out a refused permission, a locked file or a change by another program.
All pairs are synthetic.
"""
from __future__ import annotations

import pytest

from test_pair_review import needs_node, page

# An opened file that the page may write to, and one that it may not.
OPEN = "const app = mount(); const file = onDisk(); const first = file.data; await app.openFile(await file.getFile(), file); "
NO_HANDLE = "const app = mount(); const first = bytes(); await app.openFile(fileOf('batch.xls', first)); "
SAVE = "press('s', { ctrlKey: true }); click(button('Save', dialogBox())); await until(() => saveState() !== 'Writing and checking the file'); "


@needs_node
def test_save_writes_only_same_into_the_opened_file():
    got = page(OPEN + """
press("y"); press("n"); press("m");
const before = saveState(), key = press("s", { ctrlKey: true }).defaultPrevented;
const asked = dialogBox().textContent, focus = document.active.textContent;
click(button("Save", dialogBox()));
const during = [saveState(), one(all((n) => n.reviewKey === "save")).disabled];
await until(() => file.writes === 1 && saveState() !== during[0]);
return { before, key, asked, focus, during, after: saveState(), message: message(), off: one(all((n) => n.reviewKey === "save")).disabled,
  decisions: decisionsIn(file.data), other: reader.differences(first, file.data), asks: file.asked, downloads: downloads.length };
""")
    assert got["before"] == "3 unsaved changes" and got["key"]
    assert "Save to batch.xls?" in got["asked"] and "3 pairs changed" in got["asked"] and "both rows" in got["asked"]
    assert got["focus"] == "Save"
    assert got["during"] == ["Writing and checking the file", True]
    assert got["after"].startswith("All changes saved, ") and got["message"] == "Saved 3 changes" and got["off"]
    assert list(got["decisions"].values()) == ["yes", "no", "maybe"] and got["other"] == []
    assert got["asks"] == 1 and got["downloads"] == 0


@needs_node
def test_later_saves_do_not_ask_again_and_write_undone_decisions_as_blank():
    got = page(OPEN + "press('y'); press('y'); " + SAVE + "press('z', { ctrlKey: true }); const changed = saveState(); " + SAVE + """
return [changed, decisionsIn(file.data), file.asked, file.writes, reader.differences(first, file.data)];
""")
    assert got == ["1 unsaved change", {"1": "yes"}, 1, 2, []]


@needs_node
def test_nothing_to_save_writes_nothing():
    assert page(OPEN + """
const event = press("s", { ctrlKey: true });
return [event.defaultPrevented, dialogBox().open, message(), saveState(), one(all((n) => n.reviewKey === "save")).disabled, file.writes];
""") == [True, False, "No unsaved changes", "No unsaved changes", True, 0]


@needs_node
def test_a_refused_permission_keeps_the_decisions_and_can_be_given_later():
    got = page(OPEN + "file.answer = 'denied'; press('y'); " + SAVE + """
const refused = [dialogBox().open, dialogBox().textContent, saveState(), file.data === first];
file.answer = "granted";
click(button("Allow and save", dialogBox()));
await until(() => file.writes);
await until(() => saveState().startsWith("All changes saved"));
return [refused, decisionsIn(file.data), notices()];
""")
    (still_open, text, state, untouched), decisions, notices = got
    assert still_open and "needs your permission" in text and state == "1 unsaved change" and untouched
    assert decisions == {"1": "yes"} and notices == []


@needs_node
def test_a_file_changed_by_another_program_is_never_overwritten():
    got = page(OPEN + """
const other = reader.save(first, new Map([["9", "no"]])).bytes;
file.data = other;
press("y"); """ + SAVE + """
const text = dialogBox().textContent, buttons = all((n) => n.tagName === "BUTTON", dialogBox()).map((b) => b.textContent);
click(button("Download a copy", dialogBox()));
return [text, buttons, file.data === other, file.writes, downloads[0][0], decisionsIn(downloads[0][1])];
""")
    text, buttons, untouched, writes, name, copy = got
    assert "changed by another program" in text and buttons == ["Cancel", "Download a copy"]
    assert untouched and writes == 0
    assert name == "batch_reviewed.xls" and copy == {"1": "yes"}


@needs_node
def test_a_file_that_is_no_longer_a_pair_file_is_not_overwritten():
    assert page(OPEN + "file.data = new Uint8Array(100); press('y'); " + SAVE + """
return [dialogBox().textContent.includes("changed by another program"), file.writes];
""") == [True, 0]


@needs_node
def test_opening_the_file_in_excel_is_not_a_change():
    got = page(OPEN + """
const seen = first.slice();
const at = seen.findIndex((b, i) => b === 0x5C && seen[i + 1] === 0 && seen[i + 2] === 0x70 && seen[i + 3] === 0);
for (let i = 0; i < 16; i++) seen[at + 7 + i] ^= 1;
file.data = seen;
press("y"); """ + SAVE + "return [at > 0, dialogBox().open, decisionsIn(file.data), reader.differences(seen, file.data)];")
    assert got == [True, False, {"1": "yes"}, []]


@needs_node
@pytest.mark.parametrize("where, error", [
    ("closeError", "NoModificationAllowedError"), ("openError", "NoModificationAllowedError"),
    ("closeError", "AbortError"), ("readError", "NotReadableError"),
])
def test_a_locked_file_is_left_alone_and_can_be_saved_after_closing_it_in_excel(where, error):
    got = page(OPEN + f"press('y'); file.{where} = '{error}'; " + SAVE + f"""
const text = dialogBox().textContent, shown = saveState(), same = file.data === first, notice = notices().length;
file.{where} = "";
click(button("Try again", dialogBox()));
await until(() => saveState().startsWith("All changes saved"));
return [text.includes("Close it in Excel, then save again"), shown, same, notice, decisionsIn(file.data)];
""")
    assert got == [True, "1 unsaved change", True, 1, {"1": "yes"}]


@needs_node
def test_a_moved_or_deleted_file_offers_a_copy():
    got = page(OPEN + "press('y'); file.readError = 'NotFoundError'; " + SAVE + """
const text = dialogBox().textContent;
click(button("Download a copy", dialogBox()));
return [text.includes("moved, renamed or deleted"), decisionsIn(downloads[0][1]), saveState().startsWith("Downloaded as batch_reviewed.xls"), notices()];
""")
    assert got == [True, {"1": "yes"}, True, []]


@needs_node
def test_a_bad_read_back_is_not_called_saved():
    got = page(OPEN + "press('y'); file.spoil = true; " + SAVE + "return [dialogBox().textContent, saveState()];")
    assert "Do not use" in got[0] and got[1] == "1 unsaved change"


@needs_node
def test_a_save_that_could_not_be_read_back_works_the_next_time():
    got = page(OPEN + "press('y'); file.afterWrite = () => { file.readError = 'NotReadableError'; }; " + SAVE + """
const text = dialogBox().textContent, shown = saveState();
file.readError = ""; file.afterWrite = null;
click(button("Try again", dialogBox()));
await until(() => saveState().startsWith("All changes saved"));
return [text.includes("Do not use"), shown, decisionsIn(file.data)];
""")
    assert got == [True, "1 unsaved change", {"1": "yes"}]


@needs_node
def test_a_failed_check_writes_nothing_and_says_where():
    got = page("""
const broken = { ...reader, save() { throw Object.assign(new Error('Not saved: "Score Counts" B4 would change.'), { name: "PairFileError", code: "check-failed" }); } };
const app = mount({ reader: broken }), file = onDisk(), first = file.data;
await app.openFile(await file.getFile(), file);
press("y"); """ + SAVE + "return [dialogBox().textContent, file.writes, saveState()];")
    assert '"Score Counts" B4' in got[0] and got[1:] == [0, "1 unsaved change"]


@needs_node
def test_without_write_access_a_copy_is_downloaded_and_the_original_is_left_alone():
    got = page(NO_HANDLE + """
const kept = first.slice();
press("y"); press("n");
const label = one(all((n) => n.reviewKey === "save")).textContent;
press("s", { ctrlKey: true });
const text = dialogBox().textContent, box = all((n) => n.tagName === "INPUT", dialogBox())[0].disabled;
click(button("Download a copy", dialogBox()));
return { label, text, box, name: downloads[0][0], decisions: decisionsIn(downloads[0][1]), other: reader.differences(first, downloads[0][1]),
  state: saveState(), message: message(), same: kept.every((b, i) => b === first[i]) };
""")
    assert got["label"].startswith("Download a copy")
    assert "cannot write to the file" in got["text"] and "left alone" in got["text"] and got["box"] is True
    assert got["name"] == "batch_reviewed.xls" and got["decisions"] == {"1": "yes", "2": "no"} and got["other"] == []
    assert got["state"].startswith("Downloaded as batch_reviewed.xls, ")
    assert "Check that it is there" in got["message"] and got["same"]


@needs_node
def test_the_name_of_a_copy_is_not_doubled():
    assert page("return ['a.xls', 'a_reviewed.xls', 'A.XLS', 'a.b.xls'].map(review.copyName);") == [
        "a_reviewed.xls", "a_reviewed.xls", "A_reviewed.xls", "a.b_reviewed.xls"]


@needs_node
def test_a_copy_does_not_count_as_saved_in_the_opened_file():
    got = page(OPEN + """
press("y"); press("s", { ctrlKey: true });
click(button("Download a copy", dialogBox()));
const after = [saveState().startsWith("Downloaded"), one(all((n) => n.reviewKey === "save")).disabled, decisionsIn(file.data)];
""" + SAVE + "return [after, decisionsIn(file.data)];")
    assert got == [[True, False, {}], {"1": "yes"}]


@needs_node
def test_decisions_made_while_saving_stay_unsaved():
    got = page(OPEN + """
press("y"); press("s", { ctrlKey: true });
click(button("Save", dialogBox()));
file.afterWrite = () => press("n");
await until(() => file.writes === 1 && saveState() !== "Writing and checking the file");
return [saveState(), decisionsIn(file.data)];
""")
    assert got == ["1 unsaved change", {"1": "yes"}]


@needs_node
def test_save_every_few_decisions_starts_after_a_normal_save():
    got = page(OPEN + """
press("y"); press("s", { ctrlKey: true });
const [box, number] = all((n) => n.tagName === "INPUT", dialogBox());
const start = [box.checked, String(number.value)];
box.checked = true; number.value = "3";
click(button("Save", dialogBox()));
await until(() => file.writes === 1 && !saveState().startsWith("Writing"));
const on = saveState();
press("n"); press("n"); await pause(60);
const two = file.writes;
press("n");
await until(() => file.writes === 2 && !saveState().startsWith("Writing"));
return [start, on, two, message(), file.asked, Object.keys(decisionsIn(file.data)).length, saveState()];
""")
    start, on, two, message, asked, saved, state = got
    assert start == [False, "10"] and "Saves every 3 decisions" in on and two == 1
    assert "marked No|Undo" in message                       # the message of the decision stays, with its Undo
    assert asked == 1 and saved == 4 and state.startswith("All changes saved")


@needs_node
def test_an_automatic_save_that_fails_stops_and_keeps_the_decisions():
    got = page(OPEN + """
press("y"); press("s", { ctrlKey: true });
const [box, number] = all((n) => n.tagName === "INPUT", dialogBox());
box.checked = true; number.value = "1";
click(button("Save", dialogBox()));
await until(() => file.writes === 1 && !saveState().startsWith("Writing"));
file.closeError = "NoModificationAllowedError";
press("n");
await until(() => notices().length);
const failed = [dialogBox().open, notices()[0], saveState(), message()];
file.closeError = "";
press("n"); await pause(60);
return [failed, file.writes, saveState()];
""")
    (is_open, notice, state, message), writes, later = got
    assert not is_open and "Saving every decision has stopped" in notice and "Excel" in notice
    assert state == "1 unsaved change" and message.startswith("Not saved")
    assert writes == 1 and later == "2 unsaved changes"


@needs_node
def test_an_automatic_save_never_asks_for_permission():
    got = page(OPEN + """
press("y"); press("s", { ctrlKey: true });
const [box, number] = all((n) => n.tagName === "INPUT", dialogBox());
box.checked = true; number.value = "1";
click(button("Save", dialogBox()));
await until(() => file.writes === 1 && !saveState().startsWith("Writing"));
file.permission = "prompt"; press("n");
await until(() => notices().length);
return [file.asked, file.writes, notices()[0].includes("permission")];
""")
    assert got == [1, 1, True]


@needs_node
def test_saving_every_few_decisions_can_be_stopped_and_ends_with_the_file():
    got = page(OPEN + """
const turnOn = async () => {
  press("y"); press("s", { ctrlKey: true });
  const [box, number] = all((n) => n.tagName === "INPUT", dialogBox());
  box.checked = true; number.value = "2";
  click(button("Save", dialogBox()));
  await until(() => !saveState().startsWith("Writing"));
};
const command = (text) => { press("k", { ctrlKey: true }); type(field("Pair number or command"), text); press("Enter"); };
await turnOn();
command("stop saving");
const stopped = saveState().includes("Saves every");
await turnOn();
click(button("Close file"));
await app.openFile(await file.getFile(), file);
return [stopped, saveState()];
""")
    assert got == [False, "No unsaved changes"]


@needs_node
def test_a_reminder_after_25_and_50_unsaved_decisions():
    got = page(OPEN + """
const said = [];
for (let i = 1; i <= 51; i++) { press("y"); if (message().includes("time to save")) said.push([i, message()]); }
const shown = saveState(), dialog = dialogBox().open;
press("z", { ctrlKey: true }); press("z", { ctrlKey: true }); press("y");
const again = message().includes("time to save");
""" + SAVE + """
const later = [];
for (let i = 1; i <= 25; i++) { press("y"); if (message().includes("time to save")) later.push(i); }
return [said, shown, dialog, again, later];
""")
    said, state, dialog, again, later = got
    assert [n for n, _ in said] == [25, 50] and said[0][1] == "Pair 25 marked Yes. 25 unsaved changes, time to save|Undo"
    assert state == "51 unsaved changes. Time to save." and not dialog and not again and later == [25]


@needs_node
def test_closing_can_save_first():
    got = page(OPEN + """
press("y"); click(button("Close file"));
const text = dialogBox().textContent;
click(button("Stay", dialogBox()));
const stayed = title();
file.closeError = "NoModificationAllowedError";
click(button("Close file")); click(button("Save and close", dialogBox()));
await until(() => dialogBox().open && dialogBox().textContent.includes("Excel"));
const kept = title();
dialogBox().close();
file.closeError = "";
click(button("Close file")); click(button("Save and close", dialogBox()));
await until(() => css("dropzone").length);
return [text.includes("1 decision is not saved"), stayed, kept, decisionsIn(file.data)];
""")
    assert got == [True, "Pair 2", "Pair 2", {"1": "yes"}]


@needs_node
def test_a_copy_before_closing_leaves_the_file_open():
    got = page(NO_HANDLE + """
press("y"); click(button("Close file"));
click(button("Download a copy", dialogBox()));
const open = title();
click(button("Close file"));
return [open, downloads.length, css("dropzone").length];
""")
    assert got == ["Pair 2", 1, 1]


@needs_node
def test_the_file_cannot_be_closed_while_it_is_being_saved():
    got = page(OPEN + """
press("y"); press("s", { ctrlKey: true }); click(button("Save", dialogBox()));
click(button("Close file"));
const during = [Boolean(title()), dialogBox().open, message(), fire(windowListeners, "beforeunload").defaultPrevented];
press("s", { ctrlKey: true });
const second = dialogBox().open;
await until(() => saveState().startsWith("All changes saved"));
return [during, second, file.writes, fire(windowListeners, "beforeunload").defaultPrevented];
""")
    assert got == [[True, False, "Wait until the file is saved", True], False, 1, False]


@needs_node
def test_decisions_survive_an_ended_login():
    """Signing in again shows the same page: nothing is reloaded, and saving needs no server."""
    got = page(OPEN + """
press("y"); press("n");
state.active = false; app.leave();                       // the login screen is in front
const away = [press("s", { ctrlKey: true }).defaultPrevented, dialogBox().open, fire(windowListeners, "beforeunload").defaultPrevented];
state.active = true;
const back = [title(), saveState()];
""" + SAVE + "return [away, back, decisionsIn(file.data)];")
    assert got == [[False, False, True], ["Pair 3", "2 unsaved changes"], {"1": "yes", "2": "no"}]


@needs_node
def test_a_save_that_fails_after_leaving_the_screen_opens_no_dialog_there():
    got = page(OPEN + """
press("y"); file.closeError = "NoModificationAllowedError";
press("s", { ctrlKey: true }); click(button("Save", dialogBox()));
state.active = false; app.leave();
await until(() => notices().length);
return [dialogBox().open, saveState()];
""")
    assert got == [False, "1 unsaved change"]


@needs_node
def test_ctrl_s_never_opens_save_page_not_even_in_a_dialog():
    assert page(OPEN + """
click(button("Labels"));
const inDialog = press("s", { ctrlKey: true }).defaultPrevented;
dialogBox().close();
press("k", { ctrlKey: true });
return [inDialog, press("s", { ctrlKey: true }).defaultPrevented];
""") == [True, True]


# ---------------------------------------------------------------- opening with write access

@needs_node
def test_edge_and_chrome_open_the_file_with_their_picker():
    got = page("""
const file = onDisk(), calls = [];
windowListeners.showOpenFilePicker = async (options) => { calls.push(options); if (calls.length === 1) throw failure("AbortError"); return [file]; };
mount();
const zone = css("dropzone")[0], event = fire(zone, "click");
await pause(10);
const cancelled = [css("dropzone").length, css("pr-open-message")[0].textContent];
fire(css("dropzone")[0], "click"); fire(css("dropzone")[0], "click");   // a double click opens one picker
await until(() => css("pr-fields").length); passFields();
await until(() => css("pr-card").length);
press("y"); """ + SAVE + """
return [event.defaultPrevented, cancelled, calls.length, Object.values(calls[1].types[0].accept), decisionsIn(file.data)];
""")
    assert got == [True, [1, ""], 2, [[".xls"]], {"1": "yes"}]


@needs_node
def test_a_blocked_picker_falls_back_to_the_usual_one():
    got = page("""
windowListeners.showOpenFilePicker = async () => { throw failure("SecurityError"); };
mount();
fire(css("dropzone")[0], "click");
await pause(10);
return [css("pr-open-message")[0].textContent, fire(css("dropzone")[0], "click").defaultPrevented];
""")
    assert "download a copy" in got[0] and got[1] is False


@needs_node
@pytest.mark.parametrize("item, label", [
    ("{ kind: 'file', getAsFileSystemHandle: async () => file }", "Save"),
    ("{ kind: 'file', getAsFileSystemHandle: async () => { throw failure('NotAllowedError'); } }", "Download a copy"),
    ("{ kind: 'file', getAsFileSystemHandle: async () => ({ kind: 'directory' }) }", "Download a copy"),
    ("{ kind: 'file' }", "Download a copy"),
])
def test_a_dropped_file_can_be_saved_when_the_browser_allows_it(item, label):
    got = page(f"""
mount(); const file = onDisk(), item = {item};
fire(css("dropzone")[0], "drop", {{ dataTransfer: {{ types: ["Files"], files: [fileOf()], items: [item] }} }});
await until(() => css("pr-fields").length); passFields();
await until(() => css("pr-card").length);
return one(all((n) => n.reviewKey === "save")).childNodes[0];
""")
    assert got.strip() == label


@needs_node
def test_saving_from_the_commands():
    got = page(OPEN + """
const command = (text) => { press("k", { ctrlKey: true }); type(field("Pair number or command"), text); press("Enter"); };
press("y"); command("save");
const asked = dialogBox().textContent.includes("Save to batch.xls?");
dialogBox().close();
command("download a copy");
return [asked, downloads.length];
""")
    assert got == [True, 1]


@needs_node
def test_the_open_screen_says_how_saving_works():
    text = page("mount(); return root.textContent;")
    assert "Edge and Chrome" in text and "not available yet" not in text
