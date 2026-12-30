# RFP Builder: what's changed

Newest first. Each line starts with **New:** (a new feature), **Changed:** or **Fixed:**, in that order. Versions: the last number goes up for fixes and tweaks, the middle number for a new feature, the first for a change to how the folder or app is used. Each update replaces the **app** folder; your **data** folder is never touched.

## Unreleased
- **Changed:** Settings > About has a "View on GitHub" link beside the build date. It opens the project page in a new browser tab.

## v2.4.6 (2026-12-30)
- **Changed:** The black window again says in blue when you can view the app in your browser, with its address below.
- **Fixed:** After the update to v2.4.5, the black window kept repeating an error. An update left empty folders of replaced libraries behind, and Streamlit took one of them for itself. Updates now remove empty folders, and the app clears any that are left when it starts.

## v2.4.5 (2026-12-30)
- **Changed:** The app now runs on Python 3.14, which still gets regular fixes for Windows, and has newer versions of the libraries it uses, some with security fixes. The black window says which address to open if you close the page. This update also replaces the python folder, so the download is larger and takes longer than usual.

## v2.4.4 (2026-12-29)
- **Changed:** Installing an update shows a progress bar for the download, and the black window shows each step, with a bar for copying the files. The page shown meanwhile has a moving bar and the time so far. You see it from the next update on, as the version you have does the work.

## v2.4.3 (2026-12-29)
- **Changed:** The app takes about 19 MB less space: more parts of libraries that the builder never uses are left out. This update also replaces the python folder, so the download is larger and takes longer than usual.

## v2.4.2 (2026-12-29)
- **Changed:** Settings > About: "Install update" asks in a popup over Settings.

## v2.4.1 (2026-12-29)
- **Changed:** Dark mode: the theme colors are deeper, so the white text on buttons and the open tab is easy to read.
- **Changed:** Settings > Appearance: the "Default" theme color is now called "Navy".

## v2.4.0 (2026-12-29)
- **New:** Settings > About: "Check for updates" shows what's new in every version since yours, and "Install update" downloads it, backs up your data, installs it and starts the app again. If the new version doesn't start, the old one is put back.
- **New:** "Check when the app starts" (off until you tick it) shows "Update available" beside the version when there's a newer one.
- **New:** An update that is cut off, for example by a power loss, is undone at the next start.
- **New:** "Copy details" in Settings > About copies the versions and folders for a problem report.
- **Changed:** Settings > About is arranged like Network Scanner's.
- **Changed:** The app-only zip always holds the readme and the launcher too.

## v2.3.4 (2026-12-29)
- **Changed:** The Back and Next buttons stay pinned to the bottom of the window, without the empty space below them.
- **Changed:** After a build, the page scrolls to the result and its Open PDF button.
- **Changed:** Rooms tab: the move and delete buttons of each photo and room sit side by side, with less empty space.
- **Changed:** Rooms tab: in narrow windows, the room fields are two to a row so their labels and values fit.
- **Fixed:** Long section headers wrap instead of running into the Review tick.
- **Fixed:** The tops of the tabs are no longer cut off while scrolling.
- **Fixed:** Rooms tab: the delete button shows its whole icon when the preview is on.
- **Fixed:** Timeline tab: the hint in the installation end box fits.

## v2.3.3 (2026-12-28)
- **Fixed:** Files tab: the buttons beside each file show their whole icon when the preview is on.

## v2.3.2 (2026-12-28)
- **Changed:** The Review tick sits at the right edge of a section's header when there's no restore button.

## v2.3.1 (2026-12-28)
- **Changed:** The page's scroll bar is beside the form, at the line before the preview, instead of at the far right.
- **Changed:** All six project tabs fit when the preview is on.
- **Changed:** Year and rooms share one line under the project title.
- **Changed:** Build tab: missing optional files are a small grey note, so they no longer stop "Everything looks complete."
- **Changed:** The Review ticks no longer have a ? beside each one.
- **Changed:** Settings and Quit in the sidebar are slightly bigger.
- **Changed:** The revision tick on the Project tab is now "Add revision number" and sits above the logo link.
- **Changed:** Details tab: unticking a section no longer shows a note saying it's left out and kept.
- **Fixed:** Coming back from Defaults or Pick Lists returns to the spot you left every time, not only the first.

## v2.3.0 (2026-12-27)
- **New:** Revisions (off unless you tick it on the Project tab, under Cover Page): prints Rev 2, its date and what changed on the cover, and adds Rev 2 to the page footers and the file name.
- **New:** Project actions > Restore a backup puts a project back the way it was at an earlier time.
- **New:** Project actions can rename a project, or delete it to the Recycle Bin.
- **New:** The Build tab warns when timeline dates are out of order or already past.
- **Changed:** Your lists, wording and settings are backed up automatically too, in a Settings Backups folder in your data folder.
- **Changed:** Each item marked for review on the Build tab has a Clear button.
- **Changed:** The full download is about 58 MB smaller once unzipped: parts of libraries the builder never uses are left out.
- **Changed:** Every line in the changelog starts with New, Changed or Fixed.
- **Fixed:** The same project (or Settings) open in two windows no longer overwrites changes: both are kept, and you're told if both changed the same thing in a project.
- **Fixed:** A damaged project or settings file no longer shows a raw error; the builder offers to go back to a backup.
- **Fixed:** A password-protected PDF is listed under Checks, instead of the build failing.
- **Fixed:** Characters Windows doesn't allow in a typed file name (like : or ?) no longer make the build fail.
- **Fixed:** A room deleted on the Rooms tab no longer comes back.
- **Fixed:** A room's Review tick follows the room when it's renamed, and goes when it's deleted.
- **Fixed:** A photo that can't be read is skipped with a message, instead of showing a raw error.

## v2.2.4 (2026-12-26)
- **Changed:** Settings > Templates: no more hover tips on the rows, since they covered the row above.
- **Fixed:** Quit now closes the browser tab too.

## v2.2.3 (2026-12-26)
- **Changed:** The Position arrow step for photos moved from Settings > Packet to Settings > General.
- **Changed:** Settings > Templates has Default, Edit and Delete headings above their columns, with a thin line under them.

## v2.2.2 (2026-12-26)
- **Changed:** File names in Settings > Saved files and on the Files tab are links that open the file on your computer.
- **Changed:** Settings > Templates: the default circle is now beside the edit and delete buttons.

## v2.2.1 (2026-12-26)
- **Changed:** Settings > Templates is one list: pick the default, edit or delete a template right on its row.
- **Changed:** The Cover Page box on the Project tab has a link to the logo settings.
- **Fixed:** After deleting a template, file or room, the delete question closes instead of moving on to the next one.

## v2.2.0 (2026-12-26)
- **New:** A logo on the cover page. Upload it in Settings > Packet, choose Top center, Top left or Top right, or hide it.
- **Changed:** The cover tightens its gaps, then shrinks the logo, to keep a slightly long contents list on one page.
- **Changed:** Clearer wording for the Pick Lists link under Buildings on the Project tab.
- **Fixed:** The page preview shows a new accent color or cover title line right away.
- **Fixed:** The page preview (and its ? tip) no longer shifts left and right at some window sizes.

## v2.1.5 (2026-12-26)
- **Changed:** In Settings, **Use current folder** and **Back to navy** are greyed out until there's something to change back.

## v2.1.4 (2026-12-26)
- **Changed:** Settings moved from beside the title to the bottom of the sidebar, between the version and Quit.
- **Changed:** The browser tab shows the version (e.g. RFP Builder v2.1.4).

## v2.1.3 (2026-12-26)
- **Fixed:** Deleting a template also removes its folder (OneDrive's read-only mark stopped this), empty ones left from before are cleared at the next start, and you're told if a file couldn't be deleted.
- **Fixed:** Save as template with **Replace it?** no longer stops with an error after removing the old template.

## v2.1.2 (2026-12-26)
- **Changed:** Links to the place a note mentions: Defaults > Timeline (timeline note), Settings > Packet (output file name) and Pick Lists > Buildings (Buildings).
- **Changed:** Settings > General is split in two: **General** (data folder, tips) and **Packet** (packet look, room photos).
- **Changed:** A faint line in the sidebar separates Defaults and Pick Lists from the open project's items.

## v2.1.1 (2026-12-26)
- **Changed:** Shorter sidebar: New project is a **+** beside Open a project; Move to FY, Save as template and Open project folder are under **Project actions**; Defaults and Pick Lists share a row.
- **Changed:** Switching the data folder for this session moved from the sidebar to Settings > General (**Folder in use now**).
- **Changed:** Quit and the version moved from beside the title to the bottom of the sidebar.
- **Changed:** Settings > About: What's new starts closed; click it to open.

## v2.1.0 (2026-12-26)
- **New:** Settings opens as a popup with a menu on the left: General, Templates, Saved files, Appearance, Backups and About, with faint lines between the groups.
- **New:** Settings is now a ⚙️ cog beside the sidebar title.
- **New:** A ⏻ Quit button beside the cog stops the builder and closes its window (and the tab, when the browser allows it), after saving your work.
- **New:** Settings > Appearance: theme (system default, light or dark), theme color and text size for the builder on this PC. It replaces the theme choice in the ⋮ menu.
- **New:** About shows the version and build date, what's new, where your files are, library versions, and the full changelog and README.
- **New:** The version under the sidebar title is now a small link that opens About.
- **New:** Packet look shows a sample heading in the accent color that updates as you pick.
- **Changed:** The sidebar title, cog and Quit stay on one line at every text size.
- **Changed:** Settings > Files is now called Saved files, and project backups have their own section.
- **Changed:** Choosing "Use system default" in Appearance reloads the page once and reopens the project you had open.
- **Changed:** Faster start: the browser opens once the builder is ready (no more "can't connect" page), the full download includes Python's ready-to-run files so the first start doesn't have to make them, and the PDF and Word libraries load only when needed.
- **Changed:** Setup.bat installs the same exact library versions as the full zip.

## v2.0.0 (2026-12-26)
- **New:** The version number shows at the top of the sidebar.
- **Changed:** Renamed to **RFP Builder**; the launcher is now "RFP Builder.bat".
- **Changed:** Everything you make (projects, templates, saved files, library.yaml and this PC's settings) now lives in one **data** folder that updates never touch. The first start moves your old Projects folder there automatically.
- **Changed:** A new data folder starts with two generic example templates, and the built-in wording no longer names an organization. Your own templates and wording are unchanged.
- **Changed:** The full download is smaller: about 40 MB of unused libraries (Streamlit's map and chart add-ons, and pip) are left out of python\.
- **Changed:** The changelog uses version numbers (past updates renumbered v1.0.0 to v1.7.0), and app\VERSION.txt holds the version and build date.

## v1.7.0 (2026-12-18)
- **New:** Build checks warn when the packet PDF (or the Word copy) is open in another program and can't be overwritten, instead of failing with an error.
- **Fixed:** Packet: a Project Details section heading is never left alone at the bottom of a page; it moves to the next page with its content.

## v1.6.2 (2026-12-18)
- **Changed:** Packet: page titles (Project Timeline, Project Details, room names) are larger, and Project Details section headings sit in a light tinted band.

## v1.6.1 (2026-12-18)
- **Changed:** Faster tab switching.
- **Fixed:** The title no longer squeezes into a thin column for a moment while a tab loads.

## v1.6.0 (2026-12-18)
- **New:** Drag the line between the form and the preview to resize them (30–70%); the width is remembered in the browser. Double-click the line to reset.
- **Changed:** System Requirements: the Review tick moved from the panel header to each sub-section (AV Sources, Video, Audio, Conferencing, Control).
- **Fixed:** Review links jump reliably, even to sections further down a long tab.

## v1.5.0 (2026-12-18)
- **New:** Each section header has a small red "Review" tick; ticked sections (and rooms) are listed in red under Checks on the Build tab until you untick them. Click one to jump to that tab and section (it opens if collapsed).
- **New:** The sidebar Projects folder box accepts a relative location (e.g. Projects), read from inside the builder folder.
- **Changed:** Page preview fills the right side from the top bar to the bottom of the window, scrolls on its own, has a bigger "Preview" heading and a divider line; the pinned title and tabs cover only the form.
- **Changed:** Boxes not inside another box have the darker border (Rooms too); boxes inside boxes keep the light one.
- **Changed:** Less empty space above the Include checkboxes on the Details tab.
- **Changed:** Photo Position slider reaches the ‹ › arrows; the arrows no longer show a tooltip.
- **Fixed:** Empty Qty cells in the Furniture, OFE and Deinstallation tables show blank instead of a grey "None".
- **Fixed:** Build tab: the Word button is now just "📝 Word copy" (it was cut off).

## v1.4.2 (2026-12-18)
- **Changed:** The open tab is filled in (navy, or light blue in dark mode) with a bold name, like the selected sidebar button.
- **Changed:** Pick Lists: the tip moved under its tab bar.
- **Changed:** Deleting a room now asks first, like files and templates; every delete confirm says "Yes, delete".
- **Changed:** Move buttons are ↑ ↓ everywhere (with hover text). Word copy renamed "timeline and project details". Defaults/Pick Lists/Settings titles match a project title's size. "Contact Defaults" box is now "Contact".
- **Changed:** Defaults, Pick Lists and Settings open as a card over a dimmed background, like a popup. Title and ← Back share one pinned line with the tabs; the description scrolls away. The sidebar button of the open page is filled in.
- **Fixed:** Removed stray blank gaps left by hidden helper scripts (e.g. under the pinned header on Settings).

## v1.4.1 (2026-12-18)
- **Changed:** Room pages: a single photo left on the last row is centered.
- **Changed:** More how-to tips: section-level ones are blue boxes (hidden with Settings > General > Tips), field-level ones moved into hover ⓘ tooltips.
- **Changed:** Tabs look like outlined tabs, with the open one outlined, on every page.
- **Changed:** Defaults, Pick Lists and Settings: the title, Back button and tab bar stay pinned while scrolling.

## v1.4.0 (2026-12-18)
- **New:** Added this changelog.
- **New:** **Back to project** returns you to the same tab and scroll position.
- **New:** Design Intent and Deinstallation have "Include section" toggles, like Furniture, Conferencing and Control. Design Intent is off by default (older projects with text keep it on).
- **New:** Room photos: each photo has its own card with a cropped view, a **No crop** box, a **Position** slider (right shows more of the right side) and small ‹ › nudge arrows. The arrow step is set in Settings > General > Room Photos.
- **New:** Rooms with more photos than the first page holds get a "Photos per page after the first" option.
- **New:** Settings > General: photos per page for new rooms, and a switch to hide the blue how-to tips.
- **New:** Light, dark and system themes are in the ⋮ menu at the top right; the pinned header follows the theme.
- **Changed:** Sidebar has three pages: **📝 Defaults** (standard wording), **📋 Pick Lists** and **⚙️ Settings** (general, templates, saved files). All three use plain bordered boxes; Pick Lists uses tabs like the other two.
- **Changed:** "Current Project" heading in the sidebar.
- **Changed:** A startup projects folder inside the builder folder is saved as a relative location, so the builder can be moved to another PC.
- **Changed:** Boxes that hold other boxes have a slightly darker border.
- **Changed:** Removed old leftovers (run.bat, reinstall.bat, build_packet.py, unused settings).

## v1.3.0 (2026-12-17)
- **New:** Buildings: pick one or more on the Project tab, with short names (e.g. EMB) from the Buildings pick list. They print on the cover and in page headers; new fill-ins {building} and {building_short}.
- **New:** Files tab: 🗑️ delete, ⭐ save to your saved files, and "Add from your saved files".
- **New:** Furniture "Include section" toggle. Owner Furnished Equipment prints "No" when Installed is unticked.
- **New:** Pick lists edit as tables, with "Paste several at once".
- **Changed:** Built packet order: Cover, Timeline, Project Details, Room Details, BOM, Line Drawings, Architectural Drawings, Product Documentation.
- **Changed:** Cover: "Quote Submission" is now **Contact** (name, title, email, phone, notes). Site walk is a Key Dates row and comes first.
- **Changed:** library.yaml is reorganized into clear sections (older files convert automatically).
- **Fixed:** Project title fill-ins now work everywhere the title prints.

## v1.2.0 (2026-12-16)
- **New:** Small ↩️ restore button on each section (from a template or your defaults; a backup is made first).
- **New:** Conferencing and Control "Include section" toggles.
- **New:** Timeline and Details sections are collapsible panels; each milestone has a grey "Typical" hint.
- **New:** Settings tabs mirror the project tabs; accent color and file-name pattern options.
- **New:** Edit templates directly from Settings > Templates.
- **New:** Fiscal-year folders (Projects/FY28/...) and "Move to FY folder".
- **Changed:** Tabs reordered: Project, Timeline, Details, Rooms, Files, Build. Title, year, rooms and the tab bar stay pinned while scrolling.
- **Changed:** Files tab shows file sizes and totals. Faster: only the open tab is drawn.

## v1.1.0 (2026-12-15)
- **New:** Live page preview beside each tab, with your latest change highlighted.
- **New:** Library of pick lists, control presets, notes, deliverables and timeline defaults; Next/Back buttons.
- **New:** OFE and Deinstallation as quantity tables; Furniture table.
- **New:** Linked milestone dates ("By ..."/"Post ..."), timeline phase bands, warranty deliverable.
- **New:** Templates live in Projects/Templates; "Save as template"; project backups.
- **Changed:** Redesigned room pages (room data table, uniform photos, numbered photos, notes box).
- **Changed:** Year on the cover; file name "Year - Title - Rooms.pdf"; rooms entered as tags.

## v1.0.0 (2026-12-14)
- **New:** First version: portable folder with Python included; builds the cover, contents, timeline, project details and room pages, and assembles your BOM, drawings and product documents into one bookmarked PDF.
