from core.models import Trade, StopLossClassification


def classify_stop_loss(trade: Trade, recent_atr: float | None = None, avg_atr: float | None = None) -> StopLossClassification:
    """Classify a stop-loss hit as 'systematic wear' or 'logical failure'.

    Systematic wear: normal market noise within expected range (ATR-based)
    Logical failure: market regime changed, strategy assumption violated
    """
    if not trade.is_closed or trade.realized_pnl is None or trade.realized_pnl >= 0:
        return StopLossClassification.SYSTEMATIC_WEAR

    loss_pct = abs(trade.realized_pnl_pct or 0)

    # If loss is within expected 2% stop-loss range → systematic wear
    if loss_pct <= 2.5:
        if recent_atr and avg_atr and recent_atr > avg_atr * 1.5:
            return StopLossClassification.LOGICAL_FAILURE
        return StopLossClassification.SYSTEMATIC_WEAR

    # Larger losses suggest logical failure
    return StopLossClassification.LOGICAL_FAILURE


def batch_classify(trades: list[Trade]) -> dict[StopLossClassification, list[Trade]]:
    result = {StopLossClassification.SYSTEMATIC_WEAR: [], StopLossClassification.LOGICAL_FAILURE: []}
    for trade in trades:
        if trade.is_closed and (trade.realized_pnl or 0) < 0:
            classification = classify_stop_loss(trade)
            result[classification].append(trade)
    return result
