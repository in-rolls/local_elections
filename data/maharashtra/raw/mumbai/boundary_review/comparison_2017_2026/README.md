# Mumbai municipal ward boundaries, 2017 and 2026

This working comparison aligns the 227 ward numbers for review. Each row records the English boundary route from the two municipal documents when extraction succeeds, alongside total, Scheduled Caste, and Scheduled Tribe population. Blank comparisons indicate an extraction gap. A high text similarity alone cannot establish that a street or a side of a street stayed in the same ward.

To reproduce, download each official 2017 booklet in sources.csv to the filename shown and verify its SHA-256. In that directory, run the following commands with Poppler, pandas, and RapidFuzz installed, using the path to the pooled repository's October 2025 boundary gazette.

    pdftotext -raw /path/to/boundary_gazette_2025.pdf gazette-raw.txt
    python3 /path/to/compare.py

The [2026 BMC Civic Diary](https://portal.mcgm.gov.in/irj/go/km/docs/documents/HomePage%20Data/BMC%20Diary/BMC_English%20Diary_2026.pdf) lists councillors by ward and often prints a gendered title. The January gazette identifies the election winner. A directory entry requires a name and ward match to that winner, and titles such as Dr. alone leave sex unresolved. ADR reports 137 women, while SabrangIndia reports 121. Neither citywide count supplies a ward-specific outcome.
