import random
from dataclasses import dataclass
from typing import Optional


DIFFICULTIES = ("easy", "medium", "hard")
DEFAULT_DIFFICULTY = "medium"
DEFAULT_ROUND_COUNT = 10
MIN_ROUND_COUNT = 1
MAX_ROUND_COUNT = 20

OPERATOR_SYMBOLS = {
    "+": "+",
    "-": "-",
    "*": "×",
    "/": "÷",
}


@dataclass(frozen=True)
class Problem:
    question_id: str
    round_number: int
    total_rounds: int
    left: int
    right: int
    operator: str
    answer: int

    @property
    def prompt(self) -> str:
        return f"{self.left} {OPERATOR_SYMBOLS[self.operator]} {self.right}"

    def public_payload(self) -> dict:
        return {
            "question_id": self.question_id,
            "round": self.round_number,
            "total_rounds": self.total_rounds,
            "prompt": self.prompt,
            "left": self.left,
            "right": self.right,
            "operator": OPERATOR_SYMBOLS[self.operator],
        }


def normalize_difficulty(value: Optional[str]) -> str:
    if value is None:
        return DEFAULT_DIFFICULTY
    difficulty = str(value).strip().lower()
    if difficulty not in DIFFICULTIES:
        raise ValueError("difficulty must be easy, medium, or hard.")
    return difficulty


def normalize_round_count(value: Optional[int]) -> int:
    if value is None:
        return DEFAULT_ROUND_COUNT
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("round_count must be an integer.")
    if value < MIN_ROUND_COUNT or value > MAX_ROUND_COUNT:
        raise ValueError(f"round_count must be between {MIN_ROUND_COUNT} and {MAX_ROUND_COUNT}.")
    return value


def _operand_range(difficulty: str) -> tuple[int, int]:
    if difficulty == "easy":
        return 1, 12
    if difficulty == "hard":
        return 6, 24
    return 2, 16


def _choose_operator(difficulty: str, rng: random.Random) -> str:
    if difficulty == "easy":
        return rng.choice(["+", "-"])
    return rng.choice(["+", "-", "*", "/"])


def generate_problem(
    *,
    question_id: str,
    round_number: int,
    total_rounds: int,
    difficulty: str = DEFAULT_DIFFICULTY,
    rng: Optional[random.Random] = None,
) -> Problem:
    """Build a mental-arithmetic problem with an exact integer answer."""
    rng = rng or random.Random()
    difficulty = normalize_difficulty(difficulty)
    low, high = _operand_range(difficulty)
    operator = _choose_operator(difficulty, rng)

    if operator == "+":
        left = rng.randint(low, high)
        right = rng.randint(low, high)
        answer = left + right
    elif operator == "-":
        left = rng.randint(low, high)
        right = rng.randint(low, left)
        answer = left - right
    elif operator == "*":
        mul_high = 12 if difficulty != "hard" else 16
        left = rng.randint(2, mul_high)
        right = rng.randint(2, mul_high)
        answer = left * right
    else:
        right = rng.randint(2, 12 if difficulty != "hard" else 16)
        answer = rng.randint(2, 12 if difficulty != "hard" else 16)
        left = right * answer

    if not isinstance(answer, int):
        raise RuntimeError("Problem generator produced a non-integer answer.")

    return Problem(
        question_id=question_id,
        round_number=round_number,
        total_rounds=total_rounds,
        left=left,
        right=right,
        operator=operator,
        answer=answer,
    )


def evaluate_problem(problem: Problem) -> int:
    if problem.operator == "+":
        return problem.left + problem.right
    if problem.operator == "-":
        return problem.left - problem.right
    if problem.operator == "*":
        return problem.left * problem.right
    if problem.operator == "/":
        if problem.right == 0 or problem.left % problem.right != 0:
            raise ValueError("Division problem does not have an exact integer answer.")
        return problem.left // problem.right
    raise ValueError(f"Unknown operator {problem.operator}")
