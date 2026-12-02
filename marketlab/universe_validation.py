"""A VALIDATION-ONLY universe: currently-listed US names with SIC codes.

EVERY NAME HERE SURVIVED TO TODAY. That is the defining property and the
disqualifying one. Enron, Lehman, Circuit City, Nortel, Sears and several
thousand others are absent, and they are absent precisely because they did
badly. Any return computed on this list is biased upward, so this universe
supports exactly one kind of statement: "the machinery runs and the signs are
sensible."

SIC codes are current, not point-in-time, which is a second reason the same
caveat applies. Reclassifications happen; a firm's FF12 industry here is today's,
not the one it carried in 2003.

Used only to answer: does the lead-lag engine produce coherent signs on real
market history, or is something wired backwards?
"""

from __future__ import annotations

# ticker -> SIC. Grouped by intended Fama-French 12 industry for coverage, but
# the industry is assigned by the SIC mapping at runtime, never by this grouping.
VALIDATION_UNIVERSE: dict[str, int] = {
    # --- consumer nondurables / staples ---
    "KO": 2086, "PEP": 2086, "GIS": 2000, "K": 2043, "CAG": 2000, "CPB": 2030,
    "HSY": 2064, "SJM": 2033, "MO": 2111, "PM": 2111, "HRL": 2011, "TSN": 2011,
    "MKC": 2090, "NKE": 3021, "VFC": 2320, "RL": 2320, "PVH": 2320, "HBI": 2250,
    "CLX": 2842, "CHD": 2842, "PG": 2840, "CL": 2844, "EL": 2844, "KMB": 2670,
    # --- consumer durables ---
    "F": 3711, "GM": 3711, "HOG": 3751, "WHR": 3630, "LEG": 2510, "MHK": 2273,
    "GT": 3011, "BWA": 3714, "LEA": 2531,
    # --- manufacturing ---
    "BA": 3721, "LMT": 3760, "NOC": 3812, "GD": 3812, "RTX": 3728, "HON": 3728,
    "CAT": 3531, "DE": 3523, "CMI": 3510, "PCAR": 3711, "EMR": 3823, "ITW": 3540,
    "PH": 3590, "ROK": 3823, "SWK": 3420, "MMM": 3841, "IP": 2621, "WY": 2400,
    "NUE": 3312, "X": 3312, "CLF": 1000, "AA": 3334, "GE": 3600,
    # --- energy ---
    "XOM": 2911, "CVX": 2911, "COP": 1311, "EOG": 1311, "OXY": 1311, "DVN": 1311,
    "HES": 1311, "MRO": 1311, "APA": 1311, "SLB": 1389, "HAL": 1389, "BKR": 3533,
    "VLO": 2911, "PSX": 2911, "MPC": 2911, "KMI": 4922, "WMB": 4922, "OKE": 4922,
    # --- chemicals ---
    "DOW": 2821, "DD": 2820, "LYB": 2821, "PPG": 2851, "SHW": 2851, "ECL": 2840,
    "APD": 2810, "EMN": 2821, "CE": 2821, "ALB": 2810,
    # --- business equipment / tech ---
    "AAPL": 3571, "MSFT": 7372, "ORCL": 7372, "IBM": 3570, "INTC": 3674,
    "AMD": 3674, "NVDA": 3674, "TXN": 3674, "MU": 3674, "AMAT": 3559,
    "LRCX": 3559, "KLAC": 3559, "ADI": 3674, "MCHP": 3674, "QCOM": 3663,
    "CSCO": 3576, "HPQ": 3570, "WDC": 3572, "STX": 3572, "GLW": 3357,
    "APH": 3678, "TEL": 3678, "ADBE": 7372, "CRM": 7372, "INTU": 7372,
    "ADSK": 7372, "CTSH": 7379, "TDY": 3812, "KEYS": 3825,
    # --- telecom ---
    "T": 4813, "VZ": 4813, "TMUS": 4812, "LUMN": 4813, "CMCSA": 4841,
    "CHTR": 4841,
    # --- utilities ---
    "NEE": 4911, "DUK": 4911, "SO": 4911, "D": 4911, "AEP": 4911, "EXC": 4911,
    "XEL": 4911, "ED": 4911, "WEC": 4911, "ES": 4911, "PEG": 4911, "SRE": 4924,
    "PCG": 4911, "FE": 4911, "ETR": 4911, "AEE": 4911, "CMS": 4911, "DTE": 4911,
    "PPL": 4911, "CNP": 4911,
    # --- shops / retail ---
    "WMT": 5331, "TGT": 5331, "COST": 5331, "HD": 5211, "LOW": 5211,
    "TJX": 5651, "ROST": 5651, "M": 5311, "JWN": 5311, "KSS": 5311,
    "DG": 5331, "DLTR": 5331, "BBY": 5731, "ORLY": 5531, "AZO": 5531,
    "AAP": 5531, "GPC": 5013, "SYY": 5140, "MCD": 5812, "SBUX": 5812,
    "YUM": 5812, "DRI": 5812, "WEN": 5812,
    # --- healthcare ---
    "JNJ": 2834, "PFE": 2834, "MRK": 2834, "LLY": 2834, "BMY": 2834,
    "AMGN": 2836, "GILD": 2836, "BIIB": 2836, "REGN": 2836, "VRTX": 2836,
    "ABT": 3841, "MDT": 3841, "BSX": 3841, "SYK": 3841, "BDX": 3841,
    "BAX": 3841, "ZBH": 3842, "EW": 3841, "ISRG": 3841, "TMO": 3826,
    "DHR": 3826, "A": 3826, "CVS": 5912, "MCK": 5122, "CAH": 5122,
    # --- money / finance ---
    "JPM": 6021, "BAC": 6021, "WFC": 6021, "C": 6021, "GS": 6211, "MS": 6211,
    "USB": 6021, "PNC": 6021, "TFC": 6021, "SCHW": 6211, "BLK": 6282,
    "BK": 6022, "STT": 6022, "AXP": 6141, "COF": 6141, "DFS": 6141,
    "AIG": 6311, "MET": 6311, "PRU": 6311, "ALL": 6331, "TRV": 6331,
    "PGR": 6331, "CB": 6331, "AFL": 6321, "CME": 6200, "ICE": 6200,
    "NDAQ": 6200, "UNH": 6324, "CI": 6324,
    # --- other: transport, hotels, media, mining, construction ---
    "UNP": 4011, "CSX": 4011, "NSC": 4011, "UPS": 4513, "FDX": 4513,
    "DAL": 4512, "UAL": 4512, "AAL": 4512, "LUV": 4512, "MAR": 7011,
    "HLT": 7011, "MGM": 7011, "LVS": 7011, "WYNN": 7011, "CCL": 4400,
    "RCL": 4400, "DIS": 7990, "NFLX": 7841, "PARA": 7812, "NEM": 1040,
    "FCX": 1021, "VMC": 1400, "MLM": 1400, "MAS": 2430, "DHI": 1531,
    "LEN": 1531, "PHM": 1531, "NVR": 1531, "WM": 4959, "RSG": 4959,
}

SURVIVORSHIP_WARNING = (
    "VALIDATION ONLY -- SIZE PROXY. Universe is currently-listed US names, so "
    "every constituent survived; SIC codes are current, not point-in-time; size "
    "is median dollar volume, not market capitalisation. Signs and relative "
    "magnitudes only. No alpha claim is possible or intended."
)
