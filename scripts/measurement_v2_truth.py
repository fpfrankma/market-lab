"""MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V2 -- hand-adjudicated truth.

Each record is read off the actual table in the stored filing by a human and
written here with the cell it came from, so every value is auditable against
the document. This file is the gold standard the repaired parser is scored
against; it is deliberately source code rather than an opaque data blob.

Conventions
-----------
``production_bbl``     barrels of crude oil over ``production_period_months``,
                       ending at ``production_period_end``. The **most
                       inclusive** period disclosed for the current reporting
                       period -- never a sum of overlapping periods.
``hedge_bbl``          total qualifying oil-hedge volume disclosed, summed over
                       every contract period in the document, counting a
                       collar once and excluding basis, sold puts and sold
                       calls. Re-windowing to the twelve months after the
                       period end is a separate downstream step.
``production_state``   QUANTIFIED | UNQUANTIFIABLE | NOT_DISCLOSED
``hedge_state``        QUANTIFIED | UNQUANTIFIABLE | EXPLICITLY_UNHEDGED
                       | NO_DISCLOSURE | BASIS_ONLY
``source``             where the human read it: table and row, and the
                       arithmetic where a rate was expanded.
``ambiguity``          a named disclosure class when the filing is genuinely
                       open to more than one reading; feeds deliverable 7.

No returns, prices or market data were consulted in producing any record here.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DERIVED = ROOT / "data/derived"
OUT = DERIVED / "measurement_v2_gold_truth.json"

Q, U, ND = "QUANTIFIED", "UNQUANTIFIABLE", "NOT_DISCLOSED"
EU, NOD, BO = "EXPLICITLY_UNHEDGED", "NO_DISCLOSURE", "BASIS_ONLY"

TRUTH: dict[str, dict] = {

    # ---------------------------------------------------------------- DEV
    "0000950134-08-003807": dict(   # Denbury 10-K, FY2007
        production_state=Q, production_bbl=27_925 * 365,
        production_period_months=12, production_period_end="2007-12-31",
        production_source=("t33 r18 'Oil (Bbls)' = 27,925 under the section "
                           "'Production (Daily):', year ended 2007-12-31; "
                           "27,925 x 365. The same table's r33 'Oil (MBbls)' "
                           "= 134,978 sits under 'Proved Reserves:' and is a "
                           "reserve, not production."),
        hedge_state=Q, hedge_bbl=2_000 * 366,
        hedge_source=("t75 r6, Crude Oil Contracts, swap 2,000 Bbls/d for "
                      "Jan. 2008 - Dec. 2008; 2,000 x 366 (2008 is a leap "
                      "year). The 20,000 MMBtu/d rows beneath are gas."),
    ),

    "0000950134-08-008586": dict(   # Denbury 10-Q, Q1 2008
        production_state=Q, production_bbl=30_164 * 91,
        production_period_months=3, production_period_end="2008-03-31",
        production_source=("t25 r6 'Bbls/d' = 30,164 under the section "
                           "'Average daily production:', three months ended "
                           "2008-03-31; 30,164 x 91. The row carries no "
                           "commodity word -- barrels is the oil row beside "
                           "Mcf/d and BOE/d."),
        hedge_state=Q, hedge_bbl=2_000 * 275,
        hedge_source=("t15 r6, Crude Oil Contracts at March 31 2008, swap "
                      "2,000 Bbls/d for April 2008 - Dec. 2008; 2,000 x 275."),
    ),

    "0001193125-11-304766": dict(   # Chesapeake 10-Q, Q3 2011
        production_state=Q, production_bbl=21_900_000,
        production_period_months=9, production_period_end="2011-09-30",
        production_source=("t84 r6 'Oil (mmbbl)(a)' = 21.9 in the Nine Months "
                           "Ended September 30, 2011 column; 21.9 x 1e6. The "
                           "4,698 v1 took is $4,698 million of total natural "
                           "gas and oil sales in the same table."),
        hedge_state=Q, hedge_bbl=(2_808 + 1_008) * 1_000,
        hedge_source=("t15, open natural gas and oil derivative instruments "
                      "as of September 30, 2011. The block is headed "
                      "'Oil (mbbl):' -- the unit is in the section row, not "
                      "the column header, which says only 'Volume'. "
                      "Fixed-price swaps 2,808 + fixed-price knockout swaps "
                      "1,008 = 3,816 mbbl. Call options 89,243 mbbl are "
                      "written (fair value -$946m, a liability) and put no "
                      "floor under production. 'Total oil 93,059' is the sum "
                      "of the three and must not be added to them. The "
                      "December 31, 2010 columns are comparatives."),
        ambiguity=("knockout swaps: protection ceases below the barrier, so "
                   "counting them as a full floor is a judgement"),
    ),

    "0000950123-10-016609": dict(   # Encore Energy Partners 10-K, FY2009
        production_state=Q, production_bbl=10_016_000,
        production_period_months=12, production_period_end="2009-12-31",
        production_source=("t12 r5 'Oil (MBbls)' = 10,016 for the year ended "
                           "2009-12-31; 10,016 x 1,000. Cross-checks against "
                           "r9 'Oil (Bbls/D)' = 27,441 x 365 = 10,015,965."),
        hedge_state=Q,
        hedge_bbl=(880 + 5_500 + 8_385 + 1_000 + 3_885 + 1_750 + 1_000) * 365
                  + (4_880 + 2_500 + 4_385 + 325 + 1_060 + 250) * 365
                  + (750 + 2_135 + 835 + 1_300) * 366,
        hedge_source=("t94, 'our open commodity derivative contracts as of "
                      "December 31, 2009', Oil Derivative Contracts. Daily "
                      "floor and swap volumes in Bbls, expanded by contract "
                      "year: 2010 22,400 Bbl/d x 365; 2011 13,400 x 365; "
                      "2012 5,020 x 366. Cap volumes are sold calls and add "
                      "no floor. t157 is EAC's book, not the registrant's."),
    ),
    "0000950134-08-014764": dict(   # Encore Acquisition 10-Q, Q2 2008
        production_state=Q, production_bbl=4_964_000,
        production_period_months=6, production_period_end="2008-06-30",
        production_source=("t66 r 'Oil (MBbls)' = 4,964 for the six months "
                           "ended 2008-06-30. Cross-checks against "
                           "'Oil (Bbls/D)' 27,274 x 182 = 4,963,868. t56 "
                           "gives the three-month figure 2,460 MBbls, which "
                           "is inside this period and must not be added."),
        hedge_state=Q,
        hedge_bbl=(14_880 + 6_000 + 5_500 + 3_000 + 5_000) * 184
                  + (13_380 + 2_250 + 2_000 + 3_000 + 1_000) * 365
                  + (880 + 2_000) * 365
                  + (1_880 + 1_000) * 365,
        hedge_source=("t17, open oil derivative contracts as of June 30, "
                      "2008. The first block's period is in the stub-column "
                      "header, 'Period July - Dec. 2008' (184 days); the "
                      "later blocks are headed 2009, 2010 and 2011. Daily "
                      "floor and swap volumes only: the 4,000 and 5,000 "
                      "Bbl/d short floors are sold puts and the cap volumes "
                      "are sold calls, neither of which adds a floor. t50 is "
                      "the same book updated to August 5, 2008."),
    ),

    "0000945764-11-000023": dict(   # Denbury 10-Q, Q3 2011
        production_state=Q, production_bbl=60_007 * 273,
        production_period_months=9, production_period_end="2011-09-30",
        production_source=("t36 r9 'Bbls/d' = 60,007 under the section "
                           "'Average daily production volumes:', nine months "
                           "ended 2011-09-30; 60,007 x 273. t35 and t37 give "
                           "tertiary-only and per-field figures, which are "
                           "subsets of the company total."),
        hedge_state=Q,
        hedge_bbl=(52_750 * 92 + 53_250 * 91 + 54_250 * 91
                   + 54_250 * 92 + 54_250 * 92 + 16_000 * 90),
        hedge_source=("t16, outstanding commodity derivative contracts as of "
                      "September 30, 2011, in Bbls/d. Swap + collar + put per "
                      "quarter: Oct-Dec 2011 52,750 x 92; Jan-Mar 2012 "
                      "53,250 x 91; Apr-Jun 54,250 x 91; Jul-Sep 54,250 x 92; "
                      "Oct-Dec 54,250 x 92; Jan-Mar 2013 16,000 x 90. Each "
                      "quarter's 'Total' row restates its own components. The "
                      "year is stated once and the later quarters carry only "
                      "a month range."),
    ),
    # -------------------------------------------------------------- SCORE
    # Held out. Read once, by hand, after the parser was frozen. No parser
    # change was made in response to anything in this section.

    "0000798949-10-000006": dict(   # Unit Corp 10-Q, Q1 2010
        production_state=Q, production_bbl=303_000,
        production_period_months=3, production_period_end="2010-03-31",
        production_source=("t71 'Oil production (MBbls)' = 303 for the three "
                           "months ended 2010-03-31. The 343 beside it is Q1 "
                           "2009 and the 12 is a % change column."),
        hedge_state=Q, hedge_bbl=1_500 * 275,
        hedge_source=("t41, cash flow hedges outstanding at March 31, 2010. "
                      "The volume is inside the row label: \"Apr'10 - Dec'10 "
                      "Crude oil - swap 1,500 Bbl/day\"; 275 days. Every "
                      "other row is natural gas or a gas basis swap. t96 "
                      "restates the same table."),
        ambiguity="hedge volume stated in the row label, not in a column",
    ),

    "0001193125-09-036064": dict(   # Unit Corp 10-K, FY2008
        production_state=Q, production_bbl=1_261_000,
        production_period_months=12, production_period_end="2008-12-31",
        production_source=("t28/t177 'Oil production (MBbls)' = 1,261 for the "
                           "year ended 2008-12-31. t29's 'Oil (MBbls)' = "
                           "9,699 is the proved reserve."),
        hedge_state=Q, hedge_bbl=2_000 * 365,
        hedge_source=("t204 r3, cash flow hedges outstanding at December 31, "
                      "2008: \"Jan'09 - Dec'09 Sell Crude oil - swap 2,000 "
                      "Bbl/day\". t258 restates the same table."),
        ambiguity="hedge volume stated in the row label, not in a column",
    ),

    "0001539838-12-000004": dict(   # Diamondback 10-Q, Q3 2012
        production_state=Q, production_bbl=474_915,
        production_period_months=9, production_period_end="2012-09-30",
        production_source=("t38 'Oil (Bbls)' = 474,915 for the nine months "
                           "ended 2012-09-30."),
        hedge_state=Q,
        hedge_bbl=91_000 + 31_000 + 243_000 + 91_000 + 31_000 + 90_000,
        hedge_source=("t19 and t20, crude oil swaps outstanding as of "
                      "September 30, 2012. Rows whose only fair value sits in "
                      "the December 31, 2011 column had already expired by "
                      "the reporting date -- January-August 2012 (244,000 and "
                      "180,000) and December 2011 (22,500) -- and are not "
                      "outstanding. t20 holds swaps locked in from the April "
                      "2008 settlements; they still fix a price."),
        ambiguity=("an expired row is distinguishable only by which fair-value "
                   "column carries a number"),
    ),

    "0001255474-08-000006": dict(   # Whiting Petroleum 10-Q, Q1 2008
        production_state=Q, production_bbl=2_600_000,
        production_period_months=3, production_period_end="2008-03-31",
        production_source=("t41 'Oil (MMbbls)' = 2.6 for the three months "
                           "ended 2008-03-31."),
        hedge_state=Q,
        hedge_bbl=3_085_260 + 139_873 + 126_289 + 115_039 + 105_091,
        hedge_source=("t18, hedged forecasted production at March 31, 2008. "
                      "Column 3 is 'Whiting Petroleum Corp. Crude Oil (Bbl)': "
                      "Apr-Dec 2008 3,085,260; 2009 139,873; 2010 126,289; "
                      "2011 115,039; 2012 105,091. Column 11 is 'Third-party "
                      "Public Holders of Trust Units Crude Oil (Bbl)' and is "
                      "not the registrant's hedge. The 'Total' row restates "
                      "the column."),
        ambiguity=("a column scoped to third-party trust unit holders sits "
                   "beside the registrant's own"),
    ),

    "0001104659-11-010268": dict(   # SM Energy 10-K, FY2010
        production_state=Q, production_bbl=6_400_000,
        production_period_months=12, production_period_end="2010-12-31",
        production_source=("t10 'Oil (MMBbl)' = 6.4 for the year ended "
                           "2010-12-31, corroborated by 'Oil (MBbl)' = 17.4 "
                           "per day in the same table (17.4 x 365 = 6,351). "
                           "t7 and t18's 57.4 MMBbl are reserves."),
        hedge_state=Q, hedge_bbl=3_247_800 + 3_079_800,
        hedge_source=("t38 oil swaps, total 3,247,800 Bbl, and t39 oil "
                      "collars, total 3,079,800 Bbl, both as of December 31, "
                      "2010. t43 is NGL swaps, not oil. t44's 2,525,200 Bbl "
                      "of collars were entered into *after* the reporting "
                      "date, through February 18, 2011, and were not "
                      "outstanding at the period end."),
        ambiguity=("a subsequent-event derivative table sits beside the "
                   "as-of-date one"),
    ),
    "0001193125-12-206473": dict(   # Plains Exploration 10-Q, Q1 2012
        production_state=Q, production_bbl=49_700 * 91,
        production_period_months=3, production_period_end="2012-03-31",
        production_source=("No production table. The only volume in the "
                           "filing is a sentence of MD&A: \"Oil sales volumes "
                           "increased 5.6 MBbls per day to 49.7 MBbls per day "
                           "in 2012 from 44.1 MBbls per day in 2011\"; "
                           "49,700 x 91."),
        hedge_state=Q,
        hedge_bbl=40_000 * 275 + (17_000 + 13_000 + 25_000 + 5_000) * 365
                  + 20_000 * 365,
        hedge_source=("t14, outstanding commodity derivative contracts as of "
                      "March 31, 2012, under the section 'Sales of Crude Oil "
                      "Production'; the column is headed 'Daily Volumes'. "
                      "Each position is written as one line of text: "
                      "\"Apr - Dec Three-way collars (2) 40,000 Bbls $100.00 "
                      "Floor with an $80.00 Limit - Brent\". 2012 Apr-Dec "
                      "40,000 Bbl/d x 275; 2013 60,000 x 365; 2014 20,000 x "
                      "365. The 'Sales of Natural Gas Production' block "
                      "beneath is in MMBtu."),
        ambiguity=("production disclosed only in prose, as a daily *sales* "
                   "rate; every hedge position written as one line of text "
                   "inside a single cell; three-way collars floor only down "
                   "to a limit"),
    ),

    "0000950123-11-025335": dict(   # Resolute Energy 10-K, FY2010
        production_state=Q, production_bbl=2_089_000,
        production_period_months=12, production_period_end="2010-12-31",
        production_source=("t15 'Oil (MBbl)' = 2,089 for Resolute's year "
                           "ended 2010-12-31. The 543 and 1,444 beside it are "
                           "the successor and predecessor halves of 2009."),
        hedge_state=Q,
        hedge_bbl=(3_250 + 250) * 365 + (3_250 + 250) * 366 + 2_000 * 365,
        hedge_source=("t53, the table the filing introduces with \"As of "
                      "December 31, 2010, Resolute had entered into certain "
                      "derivative instruments\". Oil swap and oil collar "
                      "volumes in Bbl per day: 2011 3,250 + 250; 2012 3,250 + "
                      "250; 2013 2,000. t56 shows a different mix for the "
                      "same years and is not the as-of-date book."),
        ambiguity=("a second oil derivative table with a different mix for "
                   "the same years, introduced by a fragment"),
    ),

    "0000950123-09-057289": dict(   # PetroQuest 10-Q, Q3 2009
        production_state=Q, production_bbl=450_676,
        production_period_months=9, production_period_end="2009-09-30",
        production_source=("t22 'Oil (Bbls)' = 450,676 for the nine months "
                           "ended 2009-09-30."),
        hedge_state=Q, hedge_bbl=400 * 92,
        hedge_source=("t15, cash flow hedges at September 30, 2009. Under the "
                      "'Crude Oil:' section, one line: \"October - December "
                      "2009 Costless Collar 400 Bbls $100.00 - 168.50\". The "
                      "column is headed 'Daily Volumes', so 400 Bbl/d for 92 "
                      "days. Everything above it is natural gas. t24 restates "
                      "the same table."),
        ambiguity="hedge position written as one line of text inside a cell",
    ),
    "0001144204-11-011685": dict(   # EV Energy Partners 10-K, FY2010
        production_state=Q, production_bbl=679_000,
        production_period_months=12, production_period_end="2010-12-31",
        production_source="t166 'Oil (MBbls)' = 679 for the year ended 2010-12-31.",
        hedge_state=Q,
        hedge_bbl=int((31.5 + 27.3 + 20.7 + 15.2 + 344.2 + 469.4 + 287.3
                       + 456.8 + 511.0 + 106.0 + 194.4) * 1_000),
        hedge_source=("t213, commodity contracts outstanding, under the "
                      "section 'Oil (MBbls):'. Quarterly 2011 swaps 31.5 + "
                      "27.3 + 20.7 + 15.2; annual swaps 344.2 (2011), 287.3 "
                      "(2012), 511.0 (2013); collars 469.4 (2011) and 456.8 "
                      "(2012); 2014 swaps 106.0 and 194.4. The 'Ethane "
                      "(MBbls):' and 'Propane (MBbls):' sections beneath are "
                      "NGLs in barrels and are not oil."),
        ambiguity=("NGL blocks are quoted in barrels in the same table and "
                   "the same units as the oil block"),
    ),

    "0000950129-08-001248": dict(   # Stone Energy 10-K, FY2007
        production_state=Q, production_bbl=6_088_000,
        production_period_months=12, production_period_end="2007-12-31",
        production_source="t38 'Oil (MBbls)' = 6,088 for the year ended 2007-12-31.",
        hedge_state=Q, hedge_bbl=(3_000 + 2_000 + 3_000) * 366,
        hedge_source=("t43, zero-premium collars, 'Oil Daily Volume "
                      "(Bbls/d)': three 2008 rows at 3,000, 2,000 and 3,000 "
                      "Bbl/d. The natural gas columns beside them are in "
                      "MMBtu/d."),
        ambiguity=("the only volume disclosure is dated February 11, 2008, "
                   "six weeks after the reporting date"),
    ),

    "0001104659-13-064012": dict(   # Athlon Energy 10-Q, Q2 2013
        production_state=Q, production_bbl=1_137_000,
        production_period_months=6, production_period_end="2013-06-30",
        production_source=("t24 'Oil (MBbls)' = 1,137 for the six months "
                           "ended 2013-06-30, corroborated by 'Oil (Bbls/D)' "
                           "= 6,281 x 181 = 1,136,861."),
        hedge_state=Q,
        hedge_bbl=(150 + 6_750) * 184 + 7_950 * 365 + 1_300 * 365,
        hedge_source=("t9, open commodity derivative contracts as of June 30, "
                      "2013, in Bbl per day. July-Dec 2013: floor 150 and cap "
                      "150 are the two legs of one collar, counted once, plus "
                      "a 6,750 swap, over 184 days. 2014 swap 7,950 x 365; "
                      "2015 swap 1,300 x 365."),
    ),

    "0001172139-13-000005": dict(   # Bill Barrett 10-Q, Q2 2013
        production_state=Q, production_bbl=1_619_000,
        production_period_months=6, production_period_end="2013-06-30",
        production_source=("t105 'Oil (MBbls)' = 1,619 for the six months "
                           "ended 2013-06-30."),
        hedge_state=Q, hedge_bbl=1_527_200 + 2_205_400 + 365_000,
        hedge_source=("t44, 'As of June 30, 2013, the Company had financial "
                      "instruments in place to hedge the following volumes': "
                      "Oil (Bbls) 1,527,200 for July-December 2013, 2,205,400 "
                      "for 2014, 365,000 for 2015. Total volumes, not rates."),
        ambiguity=("t151 gives 2,624,400 Bbl for 2014 against t44's 2,205,400 "
                   "under an identically worded column header"),
    ),

    "0000893538-08-000045": dict(   # SM Energy 10-Q, Q2 2008
        production_state=Q, production_bbl=3_312_000,
        production_period_months=6, production_period_end="2008-06-30",
        production_source=("t41 'Oil (MBbl)' = 3,312 for the six months ended "
                           "2008-06-30, corroborated by 'Oil (Bbl per day)' = "
                           "18,197 x 182 = 3,311,854."),
        hedge_state=Q, hedge_bbl=4_833_000 + 5_162_500,
        hedge_source=("t47 oil swaps, total 4,833,000 Bbl, and t48 oil "
                      "collars, total 5,162,500 Bbl, both in place as of June "
                      "30, 2008. t49 onward are gas contracts in MMBtu. The "
                      "swap block splits by index -- NYMEX WTI and WCS -- "
                      "under quarter and year section rows."),
    ),
    "0001140361-09-005410": dict(   # Rosetta Resources 10-K, FY2008
        production_state=Q, production_bbl=546_400,
        production_period_months=12, production_period_end="2008-12-31",
        production_source="t71 'Oil (MBbls)' = 546.4 for the year ended 2008-12-31.",
        hedge_state=U, hedge_bbl=None,
        hedge_source=("The derivative disclosure is complete and contains no "
                      "oil: \"37% and 4% of our natural gas production was "
                      "hedged using swaps and costless collars\". Every "
                      "position in the filing is natural gas."),
        ambiguity=("a complete derivative book containing no oil position is "
                   "strong evidence of zero oil hedging, but it is not the "
                   "same as a statement that the filer does not hedge oil, "
                   "and the frozen state machine has no state for it"),
    ),

    "0001193125-10-112390": dict(   # Energen 10-Q, Q1 2010
        production_state=Q, production_bbl=1_186_000,
        production_period_months=3, production_period_end="2010-03-31",
        production_source=("t48 'Oil (MBbl)' = 1,186 for the three months "
                           "ended 2010-03-31. The 93,975 in the same table is "
                           "oil revenue in thousands."),
        hedge_state=Q, hedge_bbl=(2_988 + 3_474 + 3_130 + 336) * 1_000,
        hedge_source=("t20, transactions for the remainder of 2010 and "
                      "subsequent years. Each position is one line of text: "
                      "\"2010 2,988 MBbl $86.30 Bbl NYMEX Swaps\", then "
                      "2011 3,474 MBbl, 2012 3,130 MBbl, 2013 336 MBbl."),
        ambiguity="hedge volume stated in the row label, not in a column",
    ),

    "0000950123-11-048356": dict(   # Ivanhoe Energy 10-Q, Q1 2011
        production_state=Q, production_bbl=90_599,
        production_period_months=3, production_period_end="2011-03-31",
        production_source=("t62 'Total production' = 90,599 bbl for Q1 2011, "
                           "corroborated by 'Average daily production "
                           "(bbls/d)' = 1,007 x 90 = 90,630. The 8,119 in the "
                           "segment table is oil *revenue* in thousands."),
        hedge_state=EU, hedge_bbl=0.0,
        hedge_source=("\"no hedging contracts were in place in the first "
                      "three months of 2011\"."),
    ),

    "0000950123-09-029617": dict(   # Gasco Energy 10-Q, Q2 2009
        production_state=Q, production_bbl=22_670,
        production_period_months=6, production_period_end="2009-06-30",
        production_source=("t38 'Oil production (Bbl)' = 22,670 for the six "
                           "months ended 2009-06-30."),
        hedge_state=U, hedge_bbl=None,
        hedge_source=("t14/t48 summarise every swap agreement for 2009 "
                      "through March 2011 and all are quoted in MMBtu/day. "
                      "The oil and gas hedges monetised in May 2009 were two "
                      "gas swaps and one costless collar. No oil position is "
                      "outstanding."),
        ambiguity="complete derivative book containing no oil position",
    ),
    "0001407463-10-000062": dict(   # Pioneer Southwest 10-Q, Q2 2010
        production_state=Q, production_bbl=3_865 * 181,
        production_period_months=6, production_period_end="2010-06-30",
        production_source=("t64, 'average daily sales volumes', 'Oil (Bbls)' "
                           "= 3,865 for the six months ended 2010-06-30. The "
                           "unit says Bbls and the caption says daily; "
                           "3,865 x 181."),
        hedge_state=Q,
        hedge_bbl=(2_500 + 1_000) * 92 + (2_500 + 1_250) * 92
                  + (750 + 2_000 + 1_000) * 365 + (3_000 + 1_000) * 366
                  + (3_000 + 1_000) * 365,
        hedge_source=("t49, outstanding oil derivative contracts as of June "
                      "30, 2010, in Bbls per day, laid out with periods "
                      "across the columns and instruments down the rows. "
                      "Swaps 2,500 / 2,500 / 750 / 3,000 / 3,000; collars "
                      "2,000 in 2011; collars with short puts 1,000 / 1,250 / "
                      "1,000 / 1,000 / 1,000. Q3 and Q4 2010 are 92 days each."),
        ambiguity=("periods run across the columns and instruments down the "
                   "rows -- the transpose of the usual schedule; the short "
                   "put limits protection below 55-68 dollars but the collar "
                   "still floors above it"),
    ),

    "0001407463-09-000027": dict(   # Pioneer Southwest 10-Q, Q2 2009
        production_state=Q, production_bbl=2_961 * 181,
        production_period_months=6, production_period_end="2009-06-30",
        production_source=("t72, average daily sales volumes, 'Oil (Bbls)' = "
                           "2,961 for the six months ended 2009-06-30; "
                           "2,961 x 181."),
        hedge_state=Q, hedge_bbl=2_500 * 184 + 2_000 * 365 + 2_000 * 365,
        hedge_source=("t52, outstanding oil derivative contracts as of June "
                      "30, 2009: swaps 2,500 Bbls/day for the six months "
                      "ending December 31, 2009 (184 days) and 2,000 for "
                      "2010; collars 2,000 for 2011."),
        ambiguity="periods across the columns, instruments down the rows",
    ),

    "0000867665-13-000096": dict(   # Abraxas Petroleum 10-Q, Q3 2013
        production_state=Q, production_bbl=632_000,
        production_period_months=9, production_period_end="2013-09-30",
        production_source=("t65 'Oil sales (MBbl)' = 632 for the nine months "
                           "ended 2013-09-30."),
        hedge_state=Q,
        hedge_bbl=(1_007 + 510 + 283) * 92 + (687 + 505 + 100) * 365
                  + (560 + 500) * 365 + 963 * 366 + 500 * 365,
        hedge_source=("t40, derivative contracts at September 30, 2013. Three "
                      "fixed-price swap blocks side by side -- WTI, Brent and "
                      "LLS -- each with a 'Daily Volume (Bbl)' column. 2013 "
                      "1,007 + 510 + 283; 2014 687 + 505 + 100; 2015 560 + "
                      "500; 2016 963; 2017 500."),
        ambiguity=("the volume column is headed 'Fixed Price Swap Oil - WTI "
                   "Daily Volume (Bbl)' -- the words 'Fixed Price' sit in the "
                   "header of a volume column; and the '2013' row in a "
                   "third-quarter filing may mean the remaining quarter or "
                   "the calendar year"),
    ),

    "0001104659-07-036409": dict(   # MarkWest Energy Partners 10-Q, Q1 2007
        production_state=ND, production_bbl=None,
        production_period_months=None, production_period_end=None,
        production_source=("A midstream partnership, not a producer. t31 "
                           "reports 'Crude oil transported (Bbl/d)' 14,200 "
                           "and 'Liquids fractionated (Bbl/d)' 25,000 -- "
                           "throughput, not production. No oil is produced."),
        hedge_state=U, hedge_bbl=None,
        hedge_source=("Crude positions such as \"Crude - 1,325 Bbl/d Apr-Dec "
                      "2007\" hedge processing and marketing margins, not "
                      "the firm's own output, and there is no production for "
                      "them to be a fraction of."),
        ambiguity=("a midstream processor whose barrels are throughput; its "
                   "crude derivatives are not production hedges"),
    ),
    "0001193125-11-123184": dict(   # Unit Corp 10-Q, Q1 2011
        production_state=Q, production_bbl=556_000,
        production_period_months=3, production_period_end="2011-03-31",
        production_source=("t58 'Oil production (MBbls)' = 556 for the three "
                           "months ended 2011-03-31."),
        hedge_state=Q, hedge_bbl=4_000 * 275 + 3_000 * 366 + 1_000 * 365,
        hedge_source=("t23, cash flow hedges outstanding at March 31, 2011, "
                      "each written as one line: \"Apr'11 - Dec'11 Crude oil "
                      "- swap 4,000 Bbl/day\", then 3,000 Bbl/day for 2012 "
                      "and 1,000 for 2013. The 1,000 and 500 Bbl/day rows "
                      "below sit under a section reading \"After March 31, "
                      "2011, we entered into the following cash flow "
                      "hedges\" and were not outstanding at the period end."),
        ambiguity=("a subsequent-event block sits inside the same table as "
                   "the as-of-date one, separated only by a section row"),
    ),

    "0001104659-14-053505": dict(   # Cabot Oil & Gas 10-Q, Q2 2014
        production_state=Q, production_bbl=1_474_000,
        production_period_months=6, production_period_end="2014-06-30",
        production_source=("t36 'Crude oil and condensate (Mbbl)' = 1,474 for "
                           "the six months ended 2014-06-30."),
        hedge_state=Q, hedge_bbl=368_000,
        hedge_source=("t9, outstanding commodity derivatives as of June 30, "
                      "2014. Crude oil swaps, volume 368.0 with the unit "
                      "'Mbbl' in its own column beside it, for Jul.-Dec. "
                      "2014 at $97.00. The rows above are gas in Bcf."),
        ambiguity="the unit sits in a column of its own, next to the volume",
    ),

    "0001047469-13-002288": dict(   # Warren Resources 10-K, FY2012
        production_state=Q, production_bbl=1_108_900,
        production_period_months=12, production_period_end="2012-12-31",
        production_source=("t10 'Oil (MBbls)' = 1,108.9 for the year ended "
                           "2012-12-31."),
        hedge_state=Q, hedge_bbl=1_375 * 273,
        hedge_source=("t19, open financial derivative positions, one line: "
                      "\"BRENT Oil Put 01/01/13 - 09/30/13 1,375 Bbl/d\"; "
                      "273 days."),
        ambiguity=("the only derivative table is dated March 5, 2013, over "
                   "two months after the reporting date"),
    ),

    "0001193125-12-331638": dict(   # Bill Barrett 10-Q, Q2 2012
        production_state=Q, production_bbl=1_115_000,
        production_period_months=6, production_period_end="2012-06-30",
        production_source=("t107 'Oil (MBbls)' = 1,115 for the six months "
                           "ended 2012-06-30."),
        hedge_state=Q, hedge_bbl=975_200 + 1_679_000 + 438_000,
        hedge_source=("t51, 'As of June 30, 2012, the Company had financial "
                      "instruments in place to hedge the following volumes': "
                      "Oil (Bbls) 975,200 for July-December 2012, 1,679,000 "
                      "for 2013, 438,000 for 2014. Total volumes in barrels; "
                      "the table's '(in thousands)' caption belongs to the "
                      "financial statements above it, not to these."),
    ),

    "0001104659-13-012699": dict(   # EQT 10-K, FY2012
        production_state=U, production_bbl=None,
        production_period_months=None, production_period_end=None,
        production_source=("EQT reports only 'Natural gas, NGL and crude oil "
                           "production (MMcfe)' = 260,963 for 2012 -- a "
                           "combined equivalent. Crude oil is not disclosed "
                           "separately anywhere in the filing, and it cannot "
                           "be recovered from an Mcfe total without a guessed "
                           "mix."),
        hedge_state=U, hedge_bbl=None,
        hedge_source=("Hedging is discussed at length and every quantified "
                      "position is natural gas."),
        ambiguity="oil folded into a combined Mcfe total throughout",
    ),

    "0001010549-12-001193": dict(   # New Concept Energy 10-Q, Q3 2012
        production_state=ND, production_bbl=None,
        production_period_months=None, production_period_end=None,
        production_source=("No oil volume anywhere in the filing. The "
                           "registrant's operations are real estate and "
                           "retirement facilities."),
        hedge_state=NOD, hedge_bbl=None,
        hedge_source="No derivative disclosure of any kind.",
    ),

    "0001193125-12-067172": dict(   # Ultra Petroleum 10-K, FY2011
        production_state=Q, production_bbl=1_408_000,
        production_period_months=12, production_period_end="2011-12-31",
        production_source=("t86 r6 'Oil (Bbl)' = 1,408 under the section "
                           "'Production', in a table headed \"Year ended "
                           "December 31, 2011 (In thousands, except per unit "
                           "data)\". The scale applies: Ultra produced about "
                           "1.4 million barrels in 2011, not 1,408. t81's "
                           "11,794 and 21,287 MBbl are proved developed and "
                           "proved undeveloped reserves."),
        hedge_state=U, hedge_bbl=None,
        hedge_source=("Hedging is discussed; every quantified position in the "
                      "filing is natural gas."),
        ambiguity=("a table headed 'In thousands, except per unit data' whose "
                   "scale governs the barrel rows as well as the dollar ones "
                   "-- the direct counter-example to treating a "
                   "currency-qualified scale as money-only"),
    ),
    "0001144204-14-029268": dict(   # EV Energy Partners 10-Q, Q1 2014
        production_state=Q, production_bbl=265_000,
        production_period_months=3, production_period_end="2014-03-31",
        production_source="t69 'Oil (MBbls)' = 265 for Q1 2014.",
        hedge_state=Q, hedge_bbl=int((1_139.7 + 1_095.0) * 1_000),
        hedge_source=("t31, commodity contracts at March 31, 2014, section "
                      "'Oil (MBbls):': swaps 1,139.7 for April-December 2014 "
                      "and 1,095.0 for 2015. The 'Natural Gas (MmmBtus):' "
                      "section beneath is gas."),
    ),

    "0001104659-14-058464": dict(   # Bonanza Creek 10-Q, Q2 2014
        production_state=Q, production_bbl=2_540_600,
        production_period_months=6, production_period_end="2014-06-30",
        production_source=("t22 'Crude oil (MBbls)' = 2,540.6 for the six "
                           "months ended 2014-06-30."),
        hedge_state=Q,
        hedge_bbl=(5_870 * 92 + 6_370 * 92 + 6_000 * 90 + 5_000 * 91
                   + 2_000 * 92 + 2_000 * 92
                   + 4_326 * 92 + 4_326 * 92
                   + 2_000 * 92 + 2_000 * 92 + 6_500 * 90 + 5_500 * 91
                   + 6_500 * 92 + 6_500 * 92
                   + 5_500 * 91 + 5_500 * 91 + 5_500 * 92 + 5_500 * 92),
        hedge_source=("t15, derivative commodity contracts in place at June "
                      "30, 2014, in 'Total Volumes (Bbls/MMBtu per day)'. The "
                      "'Oil' section runs from 3Q 2014 to 4Q 2016 as swaps, "
                      "collars and 3-way collars, one row per quarter. The "
                      "'Gas' section beneath is in MMBtu per day."),
        ambiguity=("the volume column carries two units at once, 'Bbls/MMBtu "
                   "per day', resolved only by which section the row is in"),
    ),

    "0000077877-12-000116": dict(   # PDC Energy 10-Q, Q3 2012
        production_state=Q, production_bbl=1_446_700,
        production_period_months=9, production_period_end="2012-09-30",
        production_source=("t58 'Crude oil (MBbls)' = 1,446.7 for the nine "
                           "months ended 2012-09-30."),
        hedge_state=Q, hedge_bbl=int((2_397.3 + 1_691.4) * 1_000),
        hedge_source=("t79, positions in effect as of September 30, 2012, "
                      "'Crude Oil' section. Collars 203.7 + 1,105.6 + 1,052.0 "
                      "+ 36.0 = 2,397.3 MBbl and fixed-price swaps 230.5 + "
                      "1,220.9 + 240.0 = 1,691.4 MBbl, matching the 'Total "
                      "Crude Oil' row. The quantity columns are shared with "
                      "natural gas and headed 'Gas - BBtu, Oil - MBbls'."),
        ambiguity=("one quantity column serves both commodities, with the "
                   "unit chosen by the section the row sits in"),
    ),

    "0000033213-14-000004": dict(   # EQT 10-Q, Q3 2014
        production_state=U, production_bbl=None,
        production_period_months=None, production_period_end=None,
        production_source=("No oil volume anywhere. EQT reports production "
                           "only as a combined Mcfe figure."),
        hedge_state=U, hedge_bbl=None,
        hedge_source=("Extensive derivative disclosure, all natural gas: "
                      "swaps, swaptions, collars and basis swaps in Bcf."),
        ambiguity="oil folded into a combined Mcfe total throughout",
    ),

    "0001357371-13-000018": dict(   # BreitBurn Energy Partners 10-Q, Q2 2013
        production_state=U, production_bbl=None,
        production_period_months=None, production_period_end=None,
        production_source=("t32 reports 'Oil and NGL (MBoe)' = 2,493 for the "
                           "six months -- oil and NGL combined and quoted in "
                           "barrels of oil equivalent. Crude oil alone is not "
                           "disclosed."),
        hedge_source=("t11 gives oil swap and collar volumes in Bbl/d with "
                      "the years across the columns. NOT ADJUDICATED: whether "
                      "the 'Year 2013' column covers the remaining half-year "
                      "or the full year could not be settled from the filing, "
                      "and no figure is recorded rather than a guessed one."),
        ambiguity=("oil and NGL combined into one BOE line; a hedge column "
                   "headed with a year in a mid-year filing"),
    ),

    "0001104659-07-010436": dict(   # Barnwell Industries 10-Q, Q1 FY2007
        production_state=Q, production_bbl=36_000,
        production_period_months=3, production_period_end="2006-12-31",
        production_source=("t17 'Oil (Bbls)**' = 36,000 under 'Net "
                           "Production', three months ended 2006-12-31."),
        hedge_state=NOD, hedge_bbl=None,
        hedge_source="No derivative or hedging disclosure in the filing.",
    ),

    "0001140361-08-012201": dict(   # Tengasco 10-Q, Q1 2008
        production_state=ND, production_bbl=None,
        production_period_months=None, production_period_end=None,
        production_source="No oil production volume disclosed in the filing.",
        hedge_state=NOD, hedge_bbl=None,
        hedge_source="No derivative disclosure.",
    ),

    "0001364541-12-000104": dict(   # Eagle Rock Energy 10-Q, Q2 2012
        production_state=Q, production_bbl=590_524,
        production_period_months=6, production_period_end="2012-06-30",
        production_source=("t108 'Oil and condensate (Bbl)' = 590,524 for the "
                           "six months ended 2012-06-30. t101 and t104 give "
                           "condensate for the midstream and upstream "
                           "segments separately."),
        hedge_source=("NOT ADJUDICATED: the derivative disclosure is spread "
                      "across segment tables and no figure is recorded rather "
                      "than a guessed one."),
        ambiguity=("condensate reported separately for midstream and upstream "
                   "segments as well as in total"),
    ),
}


def main() -> int:
    sample = json.loads(
        (DERIVED / "measurement_v2_gold_sample.json").read_text(encoding="utf-8"))
    known = {d["accession"] for d in sample["documents"]}
    split = json.loads(
        (DERIVED / "measurement_v2_split.json").read_text(encoding="utf-8"))
    dev, score = set(split["dev"]), set(split["score"])

    unknown = sorted(set(TRUTH) - known)
    if unknown:
        print(f"ERROR: {len(unknown)} record(s) not in the frozen sample: "
              f"{unknown[:4]}")
        return 1

    out = {
        "project": "MEASUREMENT / OIL_EXPOSURE_EXTRACTION_V2",
        "adjudicated_by_hand": True,
        "returns_used": False,
        "n_records": len(TRUTH),
        "n_dev": sum(1 for a in TRUTH if a in dev),
        "n_score": sum(1 for a in TRUTH if a in score),
        "records": TRUTH,
    }
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{len(TRUTH)} adjudicated "
          f"({out['n_dev']} dev, {out['n_score']} score) -> {OUT.name}")
    print(f"remaining: {len(dev - set(TRUTH))} dev, "
          f"{len(score - set(TRUTH))} score")
    return 0


if __name__ == "__main__":
    sys.exit(main())
