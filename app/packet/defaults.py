"""Standard wording used to pre-fill a new project.

Everything here is copied into the project file when a project is created,
so you can edit any of it per project in the form. Change the text here to
change what *new* projects start with.
"""

ORG_NAME = "Your Organization"

# Timeline: phases, each with its milestones. {rooms} is replaced with the
# project's room label when the packet is built.
TIMELINE = [
    {
        "phase": "Project Preparation Phase",
        "milestones": [
            {
                "key": "assessment",
                "title": "Initial Project Assessment and Planning",
                "date": "Now - TBD",
                "bullets": [
                    "Review project scope and requirements.",
                    "Begin preliminary design concepts based on provided line drawing, "
                    "bill of materials, and desk drawings.",
                ],
            },
            {
                "key": "quote",
                "title": "Submission of Quote",
                "date": "TBD",
                "bullets": [
                    "Finalize and submit detailed quotations for the entire project, "
                    "including labor, materials, and time estimates.",
                ],
            },
        ],
    },
    {
        "phase": "Vendor Selection Phase",
        "milestones": [
            {
                "key": "selection",
                "title": "Vendor Selection",
                "date": "TBD",
                "bullets": [
                    "Await decision on vendor selection.",
                    "If selected, proceed to detailed project planning and coordination meetings.",
                ],
            },
        ],
    },
    {
        "phase": "Project Execution Phase",
        "milestones": [
            {
                "key": "planning",
                "title": "Detailed Planning and Procurement",
                "date": "Post-Selection - TBD",
                "bullets": [
                    "Finalize project plans and timelines in detail.",
                    "Begin procurement of all necessary AV equipment and materials as per "
                    "the bill of materials.",
                    "Prepare teams and schedule work in alignment with room availability "
                    "and project timeline.",
                ],
            },
            {
                "key": "review",
                "title": "Line Drawing and Work Schedule Review Meeting",
                "date": "TBD",
                "bullets": [
                    "Deliverables at this meeting will include precise placement of outlets "
                    "and/or data if needed to be installed, if electrician needed, timeline "
                    "requirements for our Facilities team.",
                ],
            },
            {
                "key": "kickoff",
                "title": "Project Pre-Kick Off Meeting",
                "date": "TBD",
                "bullets": [
                    "Ensure all preparatory work (e.g., infrastructure readiness, "
                    "preliminary setup) is completed.",
                ],
            },
            {
                "key": "install",
                "title": "Installation and Configuration",
                "date": "TBD",
                "bullets": [
                    "Execute installation of AV equipment according to the finalized "
                    "designs and specifications.",
                    "Configure and test AV systems to ensure they meet the required "
                    "standards and functionality.",
                ],
            },
        ],
    },
    {
        "phase": "Project Completion and Handover Phase",
        "milestones": [
            {
                "key": "handover",
                "title": "Final Testing and Handover",
                "date": "TBD",
                "bullets": [
                    "Conduct thorough testing of AV installation in {rooms}.",
                    "Provide training to relevant staff on the operation and maintenance "
                    "of the new AV systems.",
                    "Complete any final adjustments and hand over the upgraded room(s) "
                    "to the client.",
                ],
            },
            {
                "key": "closure",
                "title": "Project Closure",
                "date": "Post Handover",
                "bullets": [
                    "Submit final project documentation, including as-built drawings, "
                    "IP/credential lists, and any maintenance guides.",
                    "Conduct a project debrief with the client to ensure satisfaction and "
                    "gather feedback for future projects.",
                    "Create and provide a PDF training guide that meets accessibility standards.",
                ],
            },
        ],
    },
]

TIMELINE_NOTE_ROUGH = "All dates are rough estimates."
TIMELINE_NOTE_FIRM_INSTALL = "All dates are rough estimates except installation window."

# System requirement categories, in packet order.
REQUIREMENT_CATEGORIES = ["Video", "Audio", "Conferencing", "Control"]

CONTROL_BASELINE = (
    "Extron based switching/control\n"
    "- Current Extron program files will be provided by the Owner. While some "
    "changes are expected to accommodate specific room requirements, wholesale "
    "rewrites are not anticipated.\n"
    "Netgear AV line network switch\n"
    "- All relevant devices (as shown in drawings) shall connect to the college's AV VLAN\n"
    "- College will provide usable IP range for static IPs"
)

CONTROL_CUSTOM = (
    "Extron based switching/control\n"
    "- Extron programming shall be a custom implementation appropriate for a premier "
    "conference room environment. Extron control code will be provided by the Owner "
    "to be used as a reference for GUI and core user interactions (where applicable).\n"
    "Netgear AV line network switch\n"
    "- Network switch shall connect to the college's AV VLAN via preconfigured wall jack\n"
    "- College will provide usable IP range for static IPs"
)

# Deliverables. {quote}, {handover} are filled from the timeline dates and
# {rooms} from the project's room label.
DELIVERABLES = [
    "Detailed quotation ({quote})",
    "Final project plan and estimated installation time needed for scheduling (post-selection)",
    "Installed and configured AV systems in {rooms} ({handover})",
    "Demonstration of all requested features as part of final acceptance",
    "All project documentation including as-built drawings, equipment list/manuals, IP "
    "provisioning, admin credentials, and any system code/programming files (at project closure)",
    "PDF user documentation",
    "Manufacturer warranty information for all installed equipment (at project closure)",
]

# Notes you can tick on or off per project.
STANDARD_NOTES = [
    "Full equipment list in attached BOM.",
    "Items on the provided bill of materials are open to suggested replacements upon approval.",
    "OFE equipment may be substituted with approval from the Owner when required to "
    "support proposed equipment.",
    "Please treat each room as a separate project/quote.",
    "All control system programming produced for this project, including uncompiled source code, becomes the property of the Owner.",
]
DEFAULT_NOTES_ON = [0, 1, 4]

# Starting pick-list of AV sources (listed under Video).
AV_SOURCES = [
    "OFE Room PC (Default)",
    "OFE Document Camera",
    "OFE Airtame 3",
    "OFE ClickShare CX-50 Gen 2",
    "HDMI Input",
]

# Pick-list of owner furnished equipment you have used before.
OFE_LIBRARY = [
    "1X AIO Room PC",
    "1X Epson DC-21 Document Camera",
    "1X Airtame 3",
    "1X Barco ClickShare CX-50 Gen 2",
    "1X Extron TLP Pro 1025T Touchpanel",
    "1X Extron SW4 HD 4K PLUS (60-1604-01)",
    "1X Extron DTP3 T 202 (60-1869-62)",
    "1X Extron DTP R HWP 4K 231 D (60-1531-13)",
    "1X Extron DTP HDMI 4K 230 Tx (60-1271-12)",
    "1X Extron DTP HDMI 4K 230 Rx (60-1271-13)",
    "1X Extron DA2 HD 8K AE (60-1870-12)",
    "1X Biamp MRB-L-X400-C-IC6 certified meeting room bundle (950.1805.900)",
    "1X Epson PowerLite L520U projector",
    "1X Chief SYSAUW projector mount (installed)",
    "1X Furman M4320-PRO",
    "1X Furman D10-PFP",
    "1X Williams Sound WIR TX75/b assisted listening transmitter (installed)",
    "1X Standing Desk and 14U Equipment Rack (details attached)",
]


# Typical-time hints shown under each milestone on the Timeline tab (editable in Settings).
TIMELINE_HINTS = {
    "assessment": "Typical: start 5 to 6 months before install; the RFP goes out at the end.",
    "quote": "Typical: 3 to 4 weeks after the RFP goes out.",
    "selection": "Typical: 3 to 8 weeks, including the PO from procurement.",
    "planning": "Typical: 8 to 12 weeks from PO to kick-off (10 to 16 with long-lead items).",
    "review": "Typical: 4 to 6 weeks before install, so electrical/data work can be scheduled.",
    "kickoff": "Typical: 1 to 2 weeks before install; confirm the equipment has arrived.",
    "install": "Typical: 1 to 2 weeks per room; finish a week before classes start.",
    "handover": "Typical: at the end of the install window, with training.",
    "closure": "Typical: 2 to 4 weeks after handover.",
}
