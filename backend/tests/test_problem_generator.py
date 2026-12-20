import random
from itertools import combinations

import pytest

from util.problem_generator import (
    ANSWER_BOUNDS,
    DIFFICULTIES,
    MAX_GENERATION_ATTEMPTS,
    OPERAND_COUNTS,
    OPERATORS,
    DEFAULT_OPERATORS,
    Problem,
    evaluate_expression,
    evaluate_problem,
    generate_problem,
    normalize_difficulty,
    normalize_operators,
    normalize_target_score,
    normalize_time_limit_seconds,
    normalize_win_mode,
)


def _assert_problem_shape(problem: Problem, difficulty: str, allowed=DEFAULT_OPERATORS) -> None:
    assert len(problem.operands) == OPERAND_COUNTS[difficulty]
    assert len(problem.operators) == len(problem.operands) - 1
    assert set(problem.operators) <= set(allowed)
    expected = evaluate_problem(problem)
    assert problem.answer == expected
    assert isinstance(problem.answer, int)
    low, high = ANSWER_BOUNDS[difficulty]
    assert low <= problem.answer <= high
    public = problem.public_payload()
    assert "answer" not in public
    assert "total_rounds" not in public
    assert public["prompt"] == problem.prompt
    assert public["operands"] == list(problem.operands)
    assert public["question_id"] == problem.question_id
    assert public["prompt"].count(" ") == (len(problem.operands) + len(problem.operators) - 1)


def test_generated_problems_have_exact_integer_answers():
    rng = random.Random(7)
    for difficulty in DIFFICULTIES:
        for round_number in range(1, 40):
            problem = generate_problem(
                question_id=f"{difficulty}-{round_number}",
                round_number=round_number,
                difficulty=difficulty,
                rng=rng,
            )
            _assert_problem_shape(problem, difficulty)


def test_operand_counts_follow_difficulty():
    rng = random.Random(11)
    easy_counts = set()
    medium_counts = set()
    hard_counts = set()
    for index in range(80):
        easy_counts.add(len(generate_problem(
            question_id=f"easy-{index}",
            round_number=1,
            difficulty="easy",
            rng=rng,
        ).operands))
        medium_counts.add(len(generate_problem(
            question_id=f"medium-{index}",
            round_number=1,
            difficulty="medium",
            rng=rng,
        ).operands))
        hard_counts.add(len(generate_problem(
            question_id=f"hard-{index}",
            round_number=1,
            difficulty="hard",
            rng=rng,
        ).operands))
    assert easy_counts == {2}
    assert medium_counts == {3}
    assert hard_counts == {4}


def test_answer_range_bounds_per_difficulty():
    rng = random.Random(21)
    for difficulty, (low, high) in ANSWER_BOUNDS.items():
        for index in range(60):
            problem = generate_problem(
                question_id=f"{difficulty}-range-{index}",
                round_number=1,
                difficulty=difficulty,
                rng=rng,
            )
            assert isinstance(problem.answer, int)
            assert problem.answer >= 0
            assert low <= problem.answer <= high


def test_division_steps_are_exact_integers():
    rng = random.Random(99)
    found_division = False
    for difficulty in ("medium", "hard"):
        for index in range(200):
            problem = generate_problem(
                question_id=f"div-{difficulty}-{index}",
                round_number=1,
                difficulty=difficulty,
                rng=rng,
            )
            if "/" in problem.operators:
                found_division = True
            # Re-evaluating must succeed, which requires every division step to be exact.
            assert evaluate_problem(problem) == problem.answer
            values = list(problem.operands)
            ops = list(problem.operators)
            cursor = 0
            while cursor < len(ops):
                if ops[cursor] not in ("*", "/"):
                    cursor += 1
                    continue
                left, right = values[cursor], values[cursor + 1]
                if ops[cursor] == "/":
                    assert right != 0
                    assert left % right == 0
                    result = left // right
                else:
                    result = left * right
                values[cursor:cursor + 2] = [result]
                ops.pop(cursor)
    assert found_division


def test_evaluate_problem_uses_standard_precedence():
    # 3 + 5 - 2 × 4 = 3 + 5 - 8 = 0, not ((3 + 5) - 2) × 4 = 24.
    assert evaluate_expression([3, 5, 2, 4], ["+", "-", "*"]) == 0
    assert evaluate_expression([3, 5, 2, 4], ["+", "-", "×"]) == 0
    # 8 ÷ 2 × 3 = 12 because × and ÷ share precedence and run left to right.
    assert evaluate_expression([8, 2, 3], ["/", "*"]) == 12
    problem = Problem(
        question_id="precedence",
        round_number=1,
        operands=(3, 5, 2, 4),
        operators=("+", "-", "*"),
        answer=0,
    )
    assert evaluate_problem(problem) == 0
    assert problem.prompt == "3 + 5 - 2 × 4"


def test_fallback_still_satisfies_constraints(monkeypatch):
    monkeypatch.setattr("util.problem_generator.MAX_GENERATION_ATTEMPTS", 0)
    rng = random.Random(3)
    for difficulty in DIFFICULTIES:
        problem = generate_problem(
            question_id=f"fallback-{difficulty}",
            round_number=1,
            difficulty=difficulty,
            rng=rng,
        )
        _assert_problem_shape(problem, difficulty)
        assert set(problem.operators) <= {"+"}


def test_match_setting_validation():
    assert normalize_target_score(None) == 15
    assert normalize_difficulty(None) == "medium"
    assert normalize_win_mode(None) == "target_score"
    assert normalize_time_limit_seconds(None) == 60
    assert MAX_GENERATION_ATTEMPTS == 100
    try:
        normalize_target_score(10)
        raise AssertionError("Expected invalid target_score to fail")
    except ValueError:
        pass
    try:
        normalize_difficulty("extreme")
        raise AssertionError("Expected invalid difficulty to fail")
    except ValueError:
        pass
    try:
        normalize_win_mode("rounds")
        raise AssertionError("Expected invalid win_mode to fail")
    except ValueError:
        pass
    try:
        normalize_time_limit_seconds(90)
        raise AssertionError("Expected invalid time_limit_seconds to fail")
    except ValueError:
        pass


@pytest.mark.parametrize("attempts", [MAX_GENERATION_ATTEMPTS, 0])
def test_every_operator_selection_including_fallback(monkeypatch, attempts):
    monkeypatch.setattr("util.problem_generator.MAX_GENERATION_ATTEMPTS", attempts)
    rng = random.Random(17)
    for size in range(1, len(OPERATORS) + 1):
        for selection in combinations(OPERATORS, size):
            for difficulty in DIFFICULTIES:
                for index in range(10):
                    problem = generate_problem(
                        question_id="custom",
                        round_number=index + 1,
                        difficulty=difficulty,
                        operators=selection,
                        rng=rng,
                    )
                    _assert_problem_shape(problem, difficulty, selection)
                    payload = problem.public_payload()
                    assert evaluate_expression(payload["operands"], payload["operators"]) == problem.answer


def test_mod_and_percentage_precedence_and_display():
    assert evaluate_expression((2, 17, 5), ("+", "mod")) == 4
    assert evaluate_expression((30, 4, 20), ("*", "mod")) == 0
    assert evaluate_expression((4, 20, 50), ("+", "percent")) == 14
    assert evaluate_expression((50, 8, 3), ("percent", "mod")) == 1
    question = Problem("q", 1, (25, 40, 70), ("percent", "percent"), 7)
    assert evaluate_problem(question) == 7
    assert question.prompt == "(25% of 40)% of 70"
    assert Problem("q", 1, (17, 5), ("mod",), 2).prompt == "17 mod 5"
    with pytest.raises(ValueError):
        evaluate_expression((7, 0), ("mod",))
    with pytest.raises(ValueError):
        evaluate_expression((25, 3, 4), ("percent", "*"))


def test_operator_selection_validation():
    assert normalize_operators(None) == ["+", "-", "*", "/"]
    assert normalize_operators(["percent", "mod"]) == ["percent", "mod"]
    for invalid in ([], "+", {"+": 1}, ["+", "+"], ["unknown"], [{}], [None], [False]):
        with pytest.raises(ValueError):
            normalize_operators(invalid)


def test_repeated_operators_keep_each_step_meaningful():
    rng = random.Random(12)
    for op in ("/", "mod", "percent"):
        answers = set()
        for _ in range(50):
            problem = generate_problem(
                question_id="chain", round_number=1, difficulty="hard", operators=[op], rng=rng
            )
            answers.add(problem.answer)
            assert all(n > 1 for n in problem.operands[1:])
            if op == "percent":
                assert 100 not in problem.operands
        assert len(answers) > 5
