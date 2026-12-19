import random

from util.problem_generator import (
    ANSWER_BOUNDS,
    DIFFICULTIES,
    MAX_GENERATION_ATTEMPTS,
    OPERAND_COUNTS,
    OPERATOR_SETS,
    Problem,
    evaluate_expression,
    evaluate_problem,
    generate_problem,
    normalize_difficulty,
    normalize_target_score,
    normalize_time_limit_seconds,
    normalize_win_mode,
)


def _assert_problem_shape(problem: Problem, difficulty: str) -> None:
    min_operands, max_operands = OPERAND_COUNTS[difficulty]
    assert min_operands <= len(problem.operands) <= max_operands
    assert len(problem.operators) == len(problem.operands) - 1
    allowed = set(OPERATOR_SETS[difficulty])
    assert set(problem.operators) <= allowed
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
    assert hard_counts <= {4, 5}
    assert 4 in hard_counts
    assert 5 in hard_counts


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
