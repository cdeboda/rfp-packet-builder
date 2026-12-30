# RFP Builder (portable)

Builds the AV contractor RFP/RFQ packet as one PDF. Nothing to install: Python is included in this folder.

See **CHANGELOG.md** for what's new in each update. The version you have is at the bottom of the sidebar (click it for ⚙️ Settings > About) and in `app\VERSION.txt`.

## What's in the folder

- **RFP Builder.bat**: starts the builder.
- **app**: the program. Updates replace it.
- **data**: everything you make (projects, templates, saved files, pick lists and wording in `library.yaml`, and this PC's settings in `settings.json`). Updates never touch it.
- **python**: Python and the libraries the builder uses.
- **backups**: copies of your data folder made before each update (the last 5 are kept).

## Start

1. Put this whole **RFP Builder** folder wherever you like: your PC, a USB stick, a network drive or OneDrive.
2. Double-click **RFP Builder.bat**. A small black window opens, and your browser opens on the form as soon as it's ready (usually a few seconds).
3. Keep the black window open while you work. When you're done, click the **⏻ Quit** button at the bottom of the sidebar (your work is saved first; the window closes, and so does the tab when the browser allows it), or just close the black window.

If Windows shows "Windows protected your PC", click **More info**, then **Run anyway**. This only happens for files downloaded from the internet. To avoid it, right-click the downloaded zip, choose **Properties**, tick **Unblock**, and then unzip.

Everything runs on the PC you're using. Nothing is uploaded anywhere.

## Where projects are saved

Projects go in the **data** folder inside this folder, so they travel with it. To change the folder used at startup on a PC, set **Default data folder** in **⚙️ Settings > General**. To switch folders just until you close the builder, use **Folder in use now** there. A folder inside the builder's own folder is saved as a relative location (e.g. `data`), so it keeps working when the whole builder folder is moved or copied to another PC; folders elsewhere (e.g. a network share) are saved in full. In either box you can type a relative location yourself: `data`, `data\FY28`, or `..\Shared Projects` (a folder next to the builder folder).

Tip: if you keep the builder on OneDrive, set the OneDrive folder to "Always keep on this device" so the files are actually there when the builder starts.

## Making a packet

1. **New project**: click **+** beside **Open a project** in the sidebar. Give it a folder name. Under **Start from**, pick:
   - **Template: ...**: any template in the **Templates** folder inside your data folder. A new data folder starts with two examples (Hyflex Classroom and Conference Room); delete them whenever you like. Your default template is picked automatically (set it in ⚙️ Settings > Templates).
   - **Copy of: ...**: any packet you've made with the tool
   - **Blank**: the standard timeline and notes only
   - Your own templates: open a project and use **Project actions > 💾 Save as template** in the sidebar. Tick what to save: by default the wording (cover, submission details, timeline, requirements, furniture, OFE, deinstallation, deliverables, notes); optionally timeline dates, rooms and room data (no photos), product documentation files, and BOM/drawing files. It goes into a **Templates** folder inside your data folder. Delete templates or choose the default in ⚙️ Settings > Templates.
   - To change a template, click the **✏️** beside it in ⚙️ Settings > Templates. It opens in the normal tabs with an "Editing template" banner, and changes save straight into the template. Building, Move to FY and Save as template are off while editing; click **Done editing** when finished. Projects already made from the template are not affected.
   - Accidentally cleared something? each section on the Project, Timeline and Details tabs has a small **↩️** button at its right that puts that section back the way a template has it (the default template is preselected; you confirm first). Timeline dates are kept, and a backup of the project is saved first.
2. Work through the tabs:
   - **Project**: title, year, rooms (type a room and press Enter; room numbers also get a Rooms tab entry, and other text like 'SCI - 2 Rooms TBD' prints as typed), optional Buildings (pick one or more from your Buildings list, or type one and press Enter), cover details, key dates (the same dates as on the Timeline tab, plus a Site walk available on request checkbox that adds a row to Key Dates) and optional Contact details (name, title, email, phone and notes; older 'Submit quotes to' text is split into these automatically). Sending a packet again? Tick **Add revision number** under Cover Page to print the revision, its date and what changed on the cover, and to add it to the footers and the file name
   - **Timeline**: free-text dates. Assessment, planning and installation have a start and an end. Quote, handover and closure are linked: they fill in from the end of the stage they follow (handover reads 'By <install end>', closure 'Post <install end>') until you type over them; use the Link button to make one follow again.
   - **Details**: one bullet per line. Start a line with **-** to make it a sub-bullet of the line above (**--** for a third level; a long dash from Word autocorrect works too). Empty sections are left out. Each System Requirements category has its own box. AV Sources print first under their own heading, and Design Intent (off by default), Conferencing, Control and Furniture each have an Include section checkbox (unticking leaves the section out of the packet and hides its box; the text is kept). Projects with 2 or more rooms start System Requirements with 'Requirements apply to each room unless noted otherwise.' (untick to remove it). Furniture, OFE and Deinstallation are tables with a quantity column, and they print as tables too; quantity is optional for Furniture and Deinstallation. Furniture also has a Details column (separate options with ;) and an OFE checkbox, plus an optional note printed under the table.
   - **Rooms**: name, measurements, ceiling height and tiles (plus optional ceiling type, floor and seating), photos with captions, photos per page (2, 4 or 6; when a room has more photos than fit, a second dropdown sets the per-page count for the following pages, e.g. 2 to print the leftovers larger), framing for each photo (a Position slider moves the view across the photo, right showing more of its right side, with ‹ › to nudge it (step size in ⚙️ Settings > General), 50 = centered; the photo card shows the cropped result; or tick No crop), optional notes, and optional room-specific requirements (printed under Room Differences in Project Details and in a box on that room's page). When the project has more than one building, each room picks its Building (rooms start in the first one); it's shown under the room name on its page.
   - **Files**: BOM, line drawings, architectural drawings, product docs. Click a file name to open it on your computer; ✏️ renames a file, ⭐ saves a copy to your saved files for reuse, 🗑️ deletes it from the project (and its copy in the project folder; your original elsewhere is untouched). **Add from your saved files** adds files you use often without searching for them.
   - **Build**: lists anything missing (and timeline dates that are out of order or already past), then builds the PDF into the project's `output` folder
   Use **Next** and **Back** at the bottom of each tab to move through them in order.
3. Everything saves automatically as you type. You can have a project open in two windows: changes from both are kept, and if both change the same thing you're told, this window's version is kept, and the other is saved as a backup.

**Rename, delete or go back:** in **Project actions** in the sidebar, **✏️ Rename project** changes its folder name (the name in Open a project), **🗑️ Delete project** moves it to the Recycle Bin, and **↩️ Restore a backup** puts everything typed in it back the way it was at an earlier time (the current version is backed up first; photos and PDFs aren't changed). If a project's file is ever damaged, opening it offers the same backups.

**Fiscal-year folders:** when creating a project, pick or type a **Fiscal year folder** (e.g. FY28) to save it as data > FY28 > project. To file an existing project, open it and use **Project actions > 📁 Move to FY** in the sidebar (or drag its folder into the FY folder while it isn't open in the builder). Projects not in an FY folder still work.

## Defaults, Pick Lists and Settings

Defaults and Pick Lists are buttons at the bottom of the sidebar and open as pages; **← Back to project** on each returns to the tab and scroll spot you left. ⚙️ Settings is at the bottom of the sidebar, between the version and Quit, and opens as a popup over the page you're on.

**📝 Defaults**: the wording new projects start with. Its tabs follow the project tabs:

- **Project**: Cover Page (organization, cover title line, and whether new projects start with the site walk ticked) and Contact (whether the Contact block starts on, and name, title, email, phone, notes).
- **Timeline**: the timeline notes (used by every project), the milestone names and bullets new projects start with, and the grey "Typical: ..." hint shown under each milestone's date.
- **Details**: Control wording (named versions of the Control box; new projects start with the top one), the standard notes (and which are on by default), and the default Deliverables.
- **Reset Defaults** (bottom of the Project tab) puts the default wording back to the built-in starting version. Your projects are not changed.

**📋 Pick Lists**:

- Lists for Buildings, AV Sources, Video, Audio, Conferencing, Control, Furniture, OFE and Deinstallation (in the order the project tabs use them). The Buildings list has a **Short name** column (e.g. SCI) used in the page headers and {building}; the cover and room pages use the full name. When adding buildings, you can type "Science Building | SCI" to fill both at once. Tick items to move them **Up/Down** or **Delete selected**, click an item to fix its wording, type a new one in the empty row at the bottom, or use **Paste several at once** for a block of lines (and items with sub-bullets). On the Details tab, each box has **Add from your list**. **Save to my list** adds any new lines you typed in that box to its list, so the lists grow as you work.
- **Reset Pick Lists** (bottom of the page) puts the lists back to the built-in starting versions.

**⚙️ Settings**: how the builder works, in a popup with a menu on the left (General and Packet; Templates and Saved files; Appearance and Backups; About). Changes save automatically; click **Done** (or outside the popup) to close it.

- **General**: the data folder the builder opens at startup on this PC, the folder in use now, a Show tips switch for the blue how-to boxes (hover ⓘ tips always stay), and the Position arrow step for photos on the Rooms tab.
- **Packet**: packet look (accent color with a sample of how headings will look, output file name pattern with {year}, {title}, {rooms}, {fy}, {building} and {rev}), logo (a PNG or JPG printed at the top of every cover page, with its position and a switch to hide it; saved as `Cover Logo.png` in your data folder) and room photos (photos per page for new rooms).
- **Appearance**: the builder's own look on this PC: theme (system default, light or dark), theme color for buttons, the open tab and other highlights, and text size. The packet isn't changed; its accent color is under Packet.
- **Templates**: one list of your templates. Click the circle beside one to make it the default (Blank for none), **✏️** to edit a template, or **🗑️** to delete it.
- **Saved files**: your saved files (BOM, line drawings, architectural drawings, product docs) kept in a **Saved Files** folder inside your data folder. Upload or delete them here, or click a name to open the file (saving changes to it changes your saved copy); add them to a project from its Files tab.
- **Backups**: how often each project saves a backup copy of its project file, and how many to keep. `library.yaml` is backed up the same way, in a **Settings Backups** folder inside your data folder; if it's ever damaged, the builder offers the newest backup at startup.
- **About**: the version, **Check for updates** and **Install update** (see Updating below), what's new in this version, the full changelog, where your files are, this readme, and a link to the project on GitHub. **Copy details** copies the versions and folders for a problem report. The small version link at the bottom of the sidebar opens it too.

Pick lists and wording are saved as `library.yaml` in your data folder, so it travels with your projects. Pick lists show up in every project right away. Default wording only applies to new Blank projects, so changing it never rewrites a packet you've already made. To pull new defaults into an existing project, use a section's **↩️** button and pick **📝 Defaults** (available for cover wording, contact details, timeline phases, Control, deliverables and notes; timeline dates are kept).

`library.yaml` (all three pages save to it) is laid out like the tabs: `general`, `templates`, `project`, `contact`, `timeline` (notes, phases, typical times), `details` (Control wording, deliverables, standard notes) and `picklists`. Each building in the Buildings list carries its short name (`- name: Science Building` / `short: SCI`). Dates the app works out itself (ranges and linked dates) aren't stored. Settings files from older versions are converted automatically the first time this version opens them.

## Page preview

The right side of each tab shows the pages that tab creates. After you change a field (press Tab or click elsewhere), the preview redraws and your change is highlighted in yellow. When a section has several pages, it jumps to the page with your change, marked with a dot. The Files tab shows the first page of each attached PDF, and the Build tab shows every page of the last build. The preview fills the right side and scrolls on its own. The form has its own scroll bar beside that line. Drag the line between the form and the preview to make either side wider (double-click it to reset). Turn **Show page preview** off in the sidebar to give the form the full width.

**Review ticks:** each section's header (and each room) has a small red **Review** tick. Tick it to mark something to come back to; everything ticked is listed in red under Checks on the Build tab until you untick it (or click **Clear** there). Click an item there to jump straight to that section.

## Packet order

Cover with contents, Project Timeline, Project Details, Room Details (one page per room), Bill of Materials, Line Drawings, Architectural Drawings, Product Documentation.

## Room photo pages

Each room page has the same header as the rest of the packet and a measurements box (dimensions, area worked out for you, ceiling height and tiles) with a second box below for any optional fields you filled in (ceiling type, floor, seating). Photos all print the same size and are numbered through the whole packet (Photo 1, Photo 2, ...), so vendors can refer to them. If a photo gets trimmed in the wrong place, change its **Framing** (keep top, bottom, left, right, or no crop).

## Handy details

- Finished packets are named from the pattern in ⚙️ Settings > Packet, e.g. `2026 - Standard Hyflex Classroom Upgrade - R101.pdf`.

- `{rooms}`, `{title}`, `{year}`, `{fy}` (the fiscal-year folder; blank if none), `{building}` (full names), `{building_short}` (short names, e.g. TC, SCI), `{quote}`, `{install}` and `{handover}` in any text are replaced with the project's details and timeline dates.
- Photos (JPG, PNG, iPhone HEIC) are rotated upright and resized when added. The originals are untouched.
- Attached files are copied into the project folder.
- **📝 Word copy** (Build tab) saves an editable .docx. The PDF is always built from the form.

## Updating

To see if there's a newer version, choose **Check for updates** in ⚙️ Settings > About. It shows what's new in every version since yours. This needs internet, and it sends nothing about your projects. The app asks GitHub only when you choose it, unless you tick **Check when the app starts** there. It then shows **Update available** beside the version at the bottom of the sidebar when there is one. It never installs anything by itself.

**Install update** then downloads the new version, checks that it arrived intact, backs up your data, replaces the program files and starts the app again. Your data stays as it is. If the new version doesn't start, the old one is put back. A bar shows the progress of the download, and then the black window shows each step, so keep it open meanwhile. The last 5 backups made before updates are kept.

Now and then a version also needs a newer Python. The download is then much larger, and a new black window opens to finish the update while the old one closes. If it fails, both the old app and the old Python are put back.

If the update is cut off, for example by a power loss, the next start puts the old version back.

To update by hand, close the builder (the black window) first. Each release on GitHub has one or two zips:

- **RFP Builder vX.Y.Z (app only).zip**: open it and drag everything inside onto your **RFP Builder** folder, replacing what's there.
- **RFP Builder vX.Y.Z (full).zip**: the whole builder with an empty **data** folder, for a new PC or when Python or its libraries change (the release notes say so). A release without one links to the last one that has it.

Your **data** folder is never replaced.

Updating from before v2.0.0: the first start moves your old **Projects** folder to **data** and your settings into `data\settings.json`, and removes the old "Start RFP Builder.bat" once "RFP Builder.bat" is there. Nothing else changes.

**Light or dark mode:** choose it in ⚙️ Settings > Appearance (Use system default, Light or Dark). The PDF is the same either way.

## For development

The code lives in a GitHub repo. Next to the folders above it has:

- **app\run.py** starts the app for the launcher, and **app\updates.py** installs updates. `app\PYTHON.txt` says which python folder a version needs; a test fails with the right text when it's out of date.
- **tests**: automated checks, run with `python -m pytest tests`. They use a made-up sample project, never real ones.
- **build**: `make_python.py` (builds the python folder, leaves out libraries the builder never uses: pydeck, altair, pip, and precompiles it with Python 3.14 for a faster first start), `make_zips.py` (builds both release zips and runs `privacy_scan.py` on them), and `requirements.txt` / `python-version.txt` (what goes in the python folder).
- **build**, on the PC: `install.py` tests a version, makes its app-only zip and installs it (data backup first, checks on a copy of the data, and the old version put back if anything fails). `browser_check.py` opens the screens you name in a hidden browser, on a copy of the data or a made-up sample. `update_check.py` installs updates for real on pretend installs, but only when the updater, the launcher, the startup code, Python or the update's part of the screens changed. Run any of them with `--help`. The privacy check reads your private words from `data\private-words.txt` (one per line; never in the repo or a zip).
- **Setup.bat**: one-time setup on a Windows PC from a copy of the repo (downloads Python and the libraries into python\ and makes the data folder).
