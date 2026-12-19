import random

from util.problem_generator import (
    DIFFICULTIES,
    evaluate_problem,
    generate_problem,
    normalize_difficulty,
    normalize_round_count,
)


def test_generated_problems_have_exact_integer_answers():
    rng = random.Random(7)
    for difficulty in DIFFICULTIES:
        for round_number in range(1, 40):
            problem = generate_problem(
                question_id=f"{difficulty}-{round_number}",
                round_number=round_number,
                total_rounds=40,
                difficulty=difficulty,
                rng=rng,
            )
            expected = evaluate_problem(problem)
            assert problem.answer == expected
            assert isinstance(problem.answer, int)
            public = problem.public_payload()
            assert "answer" not in public
            assert public["prompt"]
            assert public["question_id"] == problem.question_id


def test_division_problems_are_exact():
    rng = random.Random(99)
    found_division = False
    for index in range(200):
        problem = generate_problem(
            question_id=f"div-{index}",
            round_number=1,
            total_rounds=1,
            difficulty="medium",
            rng=rng,
        )
        if problem.operator == "/":
            found_division = True
            assert problem.left % problem.right == 0
            assert problem.answer == problem.left // problem.right
    assert found_division


def test_round_count_and_difficulty_validation():
    assert normalize_round_count(None) == 10
    assert normalize_difficulty(None) == "medium"
    try:
        normalize_round_count(0)
        raise AssertionError("Expected invalid round_count to fail")
    except ValueError:
        pass
    try:
        normalize_difficulty("extreme")
        raise AssertionError("Expected invalid difficulty to fail")
    except ValueError:
        pass
