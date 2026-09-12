from typing import Dict, Any, Optional
from dataclasses import dataclass, field
from app.database.models import User
from app import constants as C


@dataclass
class ThresholdConfig:
    default: int = C.DEFAULT_SCORE_THRESHOLD
    min_threshold: int = C.MIN_SCORE_THRESHOLD
    max_threshold: int = C.MAX_SCORE_THRESHOLD

    # Per-role adjustments
    role_adjustments: Dict[str, int] = field(
        default_factory=lambda: dict(C.ROLE_THRESHOLD_ADJUSTMENTS)
    )


class ThresholdManager:
    """Manage per-user score thresholds with smart defaults."""

    def __init__(self, config: ThresholdConfig = None):
        self.config = config or ThresholdConfig()

    def get_user_threshold(self, user: User) -> int:
        """Get effective threshold for a user based on preferences and role."""
        base = user.preferences.get("score_threshold", self.config.default)

        # Apply role adjustment if specified
        target_role = user.preferences.get("target_role", "").lower()
        for role_key, adjustment in self.config.role_adjustments.items():
            if role_key in target_role:
                base += adjustment
                break

        return max(self.config.min_threshold, min(self.config.max_threshold, base))

    def set_user_threshold(self, user: User, threshold: int) -> int:
        """Set user's explicit threshold preference."""
        threshold = max(
            self.config.min_threshold, min(self.config.max_threshold, threshold)
        )
        user.preferences["score_threshold"] = threshold
        return threshold

    def meets_threshold(self, score: float, user: User) -> bool:
        """Check if a score meets the user's threshold."""
        return score >= self.get_user_threshold(user)

    def get_threshold_stats(self, user: User, scores: list) -> Dict[str, Any]:
        """Get statistics about threshold effectiveness."""
        if not scores:
            return {
                "threshold": self.get_user_threshold(user),
                "total": 0,
                "above": 0,
                "below": 0,
            }

        threshold = self.get_user_threshold(user)
        above = sum(1 for s in scores if s >= threshold)
        below = len(scores) - above

        return {
            "threshold": threshold,
            "total": len(scores),
            "above": above,
            "below": below,
            "above_percentage": round(above / len(scores) * 100, 1) if scores else 0,
        }


# Default instance
threshold_manager = ThresholdManager()
