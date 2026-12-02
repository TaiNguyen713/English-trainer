"""Authored (non-AI) practice content so a lesson can start without generation.
It is labelled scenario_source='bundled' everywhere in the UI."""

BUNDLED = {
    "technical": {
        "scenario_id": "TECH_001", "category": "technical", "level": "B1-B2",
        "role": "Senior Test Engineer", "learner_role": "Application Engineer",
        "topic": "Diagnostic Communication Failure",
        "context": "The latest software build has failed a regression test and you are reporting in a team meeting.",
        "objectives": ["Explain the root cause", "Discuss test evidence", "Propose corrective actions"],
        "questions": [
            {"id": "Q001", "question": "Could you explain why the test failed during the second validation cycle?",
             "expected_concepts": ["failure cause", "validation cycle"], "grammar_targets": ["past simple", "because clauses"]},
            {"id": "Q002", "question": "What caused the communication failure between the scan tool and the ECU?",
             "expected_concepts": ["ECU response", "timeout", "root cause"], "grammar_targets": ["past simple negative", "causal clauses"]},
            {"id": "Q003", "question": "What evidence do you have that the new software build is responsible?",
             "expected_concepts": ["logs", "comparison with previous build"], "grammar_targets": ["present perfect", "relative clauses"]},
            {"id": "Q004", "question": "How did you reproduce the problem, and how many times did it happen?",
             "expected_concepts": ["reproduction steps", "frequency"], "grammar_targets": ["question formation", "past simple"]},
            {"id": "Q005", "question": "What would you recommend we do next, and when can we retest?",
             "expected_concepts": ["next action", "deadline"], "grammar_targets": ["modal verbs", "future with will"]},
            {"id": "Q006", "question": "If the same failure happens again after the fix, what will you check first?",
             "expected_concepts": ["contingency", "first check"], "grammar_targets": ["first conditional"]},
        ],
    },
    "business": {
        "scenario_id": "BUS_001", "category": "business", "level": "B1-B2",
        "role": "Project Manager", "learner_role": "Application Engineer",
        "topic": "Delivery Deadline Update",
        "context": "The project manager wants a status update because a customer deadline is at risk.",
        "objectives": ["Report progress", "Explain delay", "Agree on a new plan"],
        "questions": [
            {"id": "Q001", "question": "Where are we with the delivery, and are we still on schedule?",
             "expected_concepts": ["progress", "schedule"], "grammar_targets": ["present perfect", "present continuous"]},
            {"id": "Q002", "question": "What is the biggest risk to the deadline, in your opinion?",
             "expected_concepts": ["risk", "impact"], "grammar_targets": ["superlatives", "opinion phrases"]},
            {"id": "Q003", "question": "If we add one more engineer, could you finish by Friday?",
             "expected_concepts": ["resources", "date"], "grammar_targets": ["second conditional", "modal verbs"]},
        ],
    },
    "daily": {
        "scenario_id": "DAY_001", "category": "daily", "level": "B1-B2",
        "role": "Friendly Neighbour", "learner_role": "Resident",
        "topic": "Weekend Plans with the Family",
        "context": "You meet a neighbour in the lift on Friday evening.",
        "objectives": ["Describe plans", "Ask follow-up questions", "Keep a natural conversation"],
        "questions": [
            {"id": "Q001", "question": "Hi! Do you have any plans for the weekend?",
             "expected_concepts": ["plans"], "grammar_targets": ["going to", "present continuous for future"]},
            {"id": "Q002", "question": "That sounds nice. What did you do with the kids last weekend?",
             "expected_concepts": ["past activity", "family"], "grammar_targets": ["past simple"]},
            {"id": "Q003", "question": "Have you ever been to the new shopping centre downtown?",
             "expected_concepts": ["experience"], "grammar_targets": ["present perfect experience"]},
            {"id": "Q004", "question": "I need a new school bag for my daughter. Where would you suggest I go?",
             "expected_concepts": ["recommendation", "place"], "grammar_targets": ["modal verbs", "prepositions of place"]},
        ],
    },
}
