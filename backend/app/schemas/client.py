from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class IncomeStability(str, Enum):
    salaried_government = "salaried_government"
    dual_income = "dual_income"
    salaried = "salaried"
    professional = "professional"
    pension = "pension"
    business_irregular = "business_irregular"
    trading_income = "trading_income"
    none = "none"


class GoalType(str, Enum):
    emergency = "emergency"
    wealth = "wealth"
    education = "education"
    retirement = "retirement"
    medical = "medical"
    home = "home"
    income = "income"  # decumulation: monthly income from an existing corpus


class Goal(BaseModel):
    name: str
    type: GoalType
    years: float = Field(ge=0, description="Years until the goal (for income goals: income horizon)")
    target_today: float | None = Field(None, ge=0, description="Cost in today's rupees (lump-sum goals)")
    inflation_key: str = "general"
    existing_corpus: float = Field(0, ge=0, description="Existing savings earmarked for this goal")
    # retirement accumulation
    monthly_expense_today: float | None = None
    years_in_retirement: float | None = None
    # income / decumulation
    corpus: float | None = None
    pension_monthly: float | None = None
    pension_indexed: bool = False
    priority: int = 1


class ClientInput(BaseModel):
    name: str
    age: int = Field(ge=18, le=100)
    city: str = ""
    occupation: str = ""
    income_monthly: float = Field(ge=0, description="Take-home income per month")
    other_income_monthly: float = Field(0, ge=0)
    income_stability: IncomeStability
    expenses_monthly: float = Field(ge=0)
    emi_monthly: float = Field(0, ge=0)
    dependants: int = Field(0, ge=0)
    emergency_fund: float = Field(0, ge=0, description="Liquid savings currently available for emergencies")
    retired: bool = False
    fno_trading_history: bool = False
    fno_net_losses: bool = False
    tolerance_answers: dict[str, str] = Field(default_factory=dict)
    goals: list[Goal]
    client_requests: list[str] = Field(default_factory=list, description="Free-text asks from the client")
    assumptions_note: str = ""

    @property
    def total_income(self) -> float:
        return self.income_monthly + self.other_income_monthly

    @property
    def monthly_surplus(self) -> float:
        return max(0.0, self.total_income - self.expenses_monthly - self.emi_monthly)
