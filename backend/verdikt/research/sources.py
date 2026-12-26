"""Which official texts the legal research library copies. Official publishers only.

Same publishers and versions as the strategy library (verdikt/legal/sources.py),
but whole sections, so lawyers can read and search all of each provision.

To update: change the lists or the pinned versions in verdikt/legal/sources.py, then run
    ~/miniconda3/envs/agent/bin/python -m verdikt.research.fetch    (from backend/)
and review the diff of research_library.json, then load it:
    ~/miniconda3/envs/agent/bin/python -m verdikt.research.load
"""

# U.S. Code Title 8 sections (the INA), whole sections. Family-based immigration.
# Comments are the official section headings (checked against the fetched files, 2026-12-01).
USC_SECTIONS = [
    "1101",   # INA 101   Definitions
    "1151",   # INA 201   Worldwide level of immigration
    "1152",   # INA 202   Numerical limitations on individual foreign states
    "1153",   # INA 203   Allocation of immigrant visas
    "1154",   # INA 204   Procedure for granting immigrant status
    "1155",   # INA 205   Revocation of approval of petitions; effective date
    "1182",   # INA 212   Inadmissible aliens
    "1183a",  # INA 213A  Requirements for sponsor's affidavit of support
    "1186a",  # INA 216   Conditional permanent resident status for certain alien spouses and sons and daughters
    "1201",   # INA 221   Issuance of visas
    "1202",   # INA 222   Application for visas
]

# Code of Federal Regulations, whole sections: (title, "part.section"). Comments are the official headings.
CFR_SECTIONS = [
    (8, "103.2"),     # Submission and adjudication of benefit requests
    (8, "204.1"),     # General information about immediate relative and family-sponsored petitions
    (8, "204.2"),     # Petitions for relatives, widows and widowers, and abused spouses and children
    (8, "205.1"),     # Automatic revocation
    (8, "205.2"),     # Revocation on notice
    (8, "213a.1"),    # Definitions (affidavit of support)
    (8, "213a.2"),    # Use of affidavit of support
    (8, "216.4"),     # Joint petition to remove conditional basis of lawful permanent resident status for alien spouse
    (22, "42.21"),    # Immediate relatives
    (22, "42.31"),    # Family-sponsored immigrants
    (22, "42.62"),    # Personal appearance and interview of applicant
    (22, "42.63"),    # Definitions (immigrant visa application)
    (22, "42.65"),    # Supporting documents
    (22, "42.66"),    # Medical examination
    (22, "42.81"),    # Procedure in refusing immigrant visas
]
