# IMMUTABLE RISK PARAMETERS
# These values are the absolute authority.
# NO strategy, NO evolution, NO configuration can override them.
# Modifying this file requires human review and approval.

PER_TRADE_MAX_RISK_PCT = 2.0          # Max 2% of equity risked per trade
DAILY_MAX_LOSS_PCT = 6.0              # Max 6% daily loss triggers cooling period
MIN_RISK_REWARD_RATIO = 1.5           # Minimum 1:1.5 risk:reward
COOLING_PERIOD_HOURS = 4              # Mandatory pause after daily limit hit
CONSECUTIVE_SL_TRIGGER = 3            # 3 consecutive 2% SLs trigger review
MIN_WINRATE_THRESHOLD = 40.0          # 40% winrate triggers evolution review
EVOLUTION_REVIEW_TRADE_COUNT = 50     # Number of trades for review window

# TRAILING STOP
# Adjusted for ATR-based trailing (BTC/ETH/SOL 0.7% activation, 0.2% trail)
TRAILING_START_PCT = 0.7              # Activate trailing after 0.7% profit
TRAILING_DRAWDOWN_PCT = 0.2           # Trail at 0.2% drawdown from peak

# ATR SL/TP MINIMUM FLOORS
# SL floor at 2% keeps trades alive through normal 5m volatility.
# TP floor set so that TP is reachable within backtest's 60-bar force close.
SL_MIN_PCT = 2.0                      # Minimum SL distance = 2% of entry
TP_MIN_PCT = 4.0                      # Minimum TP distance = 4% of entry

# CONSECUTIVE LOSS POSITION SCALING
CONSECUTIVE_LOSS_2_SCALE = 0.75       # 75% size after 2 consecutive losses
CONSECUTIVE_LOSS_3_SCALE = 0.50       # 50% size after 3+ consecutive losses
