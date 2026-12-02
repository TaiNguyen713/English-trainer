"""Authored grammar content (B1->B2). Answers are checked deterministically, not by AI.
Each topic: rule, examples, guided exercises, test items and speaking prompts.
Exercise: (type, prompt, [accepted answers], explanation)."""

def _ex(rows):
    return [{"type": t, "prompt": p, "answers": a, "explanation": e} for t, p, a, e in rows]

TOPICS = {
 "past_vs_perfect": {
  "title": "Past simple vs present perfect", "day": "tue", "errors": ["verb_tense", "grammar"],
  "rule": ["Past simple = finished time in the past (yesterday, last week, in 2023).",
           "Present perfect (have/has + past participle) = experience or a past action that matters now; no finished time.",
           "Negative past simple: did not + base verb. Never 'did not responded'."],
  "examples": ["The test failed yesterday.", "We have tested this build three times.", "The ECU did not respond to the request."],
  "guided": _ex([
    ("fill", "Yesterday the scan tool ____ (lose) the connection.", ["lost"], "Finished time (yesterday) -> past simple."),
    ("fill", "We ____ (not / see) this error before today.", ["have not seen", "haven't seen", "did not see"], "Up to now -> present perfect is best; 'did not see' is fine with a finished time."),
    ("fix", "Fix: The ECU not response to the request.", ["The ECU did not respond to the request.", "The ECU didn't respond to the request."], "Negative past simple needs did not + base verb."),
    ("fill", "____ you ever flash this module? (flash)", ["Have you ever flashed", "Have"], "Experience without a time -> present perfect. Answer with 'Have' or the full phrase."),
  ]),
  "test": _ex([
    ("fill", "The communication ____ (fail) at 10 a.m. yesterday.", ["failed"], "Finished time -> past simple."),
    ("fix", "Fix: I am working here since 2022.", ["I have worked here since 2022.", "I have been working here since 2022."], "'Since' with a state up to now -> present perfect."),
  ]),
  "speaking": ["Tell me about a problem you fixed last week. Use at least two past simple sentences.",
               "What have you learned about diagnostics this year? Use the present perfect."]},
 "question_formation": {
  "title": "Question formation (do / does / did)", "day": "tue", "errors": ["word_order", "grammar"],
  "rule": ["Questions in the present/past simple need do/does/did + subject + base verb.",
           "With did, the main verb stays in the base form: 'Did the test fail?' not 'Did the test failed?'.",
           "Wh-questions: question word + auxiliary + subject + verb."],
  "examples": ["Did you reproduce the issue?", "How often does it happen?", "Why did the ECU stop responding?"],
  "guided": _ex([
    ("fix", "Fix: You reproduced the problem yesterday? (make a normal question)", ["Did you reproduce the problem yesterday?"], "Past simple question: Did + subject + base verb."),
    ("fill", "Where ____ the failure happen? (did/does)", ["did"], "Past event -> did."),
    ("fix", "Fix: How many times it happens?", ["How many times does it happen?"], "Present simple question needs does + base verb."),
    ("fix", "Fix: Did the build passed the test?", ["Did the build pass the test?"], "After did, use the base verb."),
  ]),
  "test": _ex([
    ("fix", "Fix: What time the meeting started?", ["What time did the meeting start?"], "Wh- + did + subject + base verb."),
    ("fill", "____ she work on the diagnostic tool? (does/do)", ["does"], "She -> does."),
  ]),
  "speaking": ["Imagine you interview a new colleague. Ask three questions about their last project.",
               "Ask me three questions about a test I ran yesterday."]},
 "linking_clauses": {
  "title": "Linking ideas: because, so, although, which", "day": "tue", "errors": ["grammar", "word_order"],
  "rule": ["because = reason; so = result.", "although/even though = contrast, followed by a full clause.",
           "which/that add information about a thing: 'the tool, which we updated, still failed'."],
  "examples": ["The test failed because the ECU did not respond.", "The ECU did not respond, so the test failed.",
               "Although the fix worked, we will retest."],
  "guided": _ex([
    ("fill", "The test failed ____ the ECU did not respond. (because/so)", ["because"], "Reason -> because."),
    ("fill", "The ECU did not respond, ____ the test failed. (because/so)", ["so"], "Result -> so."),
    ("fix", "Fix: Although the fix worked, but we will retest.", ["Although the fix worked, we will retest."], "Do not use although and but together."),
    ("fill", "The scan tool, ____ we updated last week, still failed. (which/who)", ["which"], "A thing -> which."),
  ]),
  "test": _ex([
    ("fill", "We delayed the release ____ the regression test failed. (because/so)", ["because"], "Reason -> because."),
    ("fix", "Fix: Even though it was late, but we finished.", ["Even though it was late, we finished."], "No 'but' after even though."),
  ]),
  "speaking": ["Explain why a test failed. Use because and so.",
               "Describe a good result with a problem. Use although."]},
 "articles": {
  "title": "Articles: a / an / the / no article", "day": "tue", "errors": ["article"],
  "rule": ["a/an = one of many, first mention. the = specific, already known.",
           "No article for general plural/uncountable nouns: 'ECUs need power'.",
           "Singular countable nouns always need a determiner: 'the tool', 'a request'."],
  "examples": ["We found a bug in the ECU software.", "The bug only happens at startup.", "Engineers like clear logs."],
  "guided": _ex([
    ("fill", "We sent ____ request to the ECU. (a/an/the)", ["a"], "First mention, one of many -> a."),
    ("fill", "____ request did not get a response. (A/The)", ["the"], "Already mentioned -> the."),
    ("fix", "Fix: Tool sent request when ECU was off.", ["The tool sent a request when the ECU was off."], "Singular countable nouns need an article."),
    ("fill", "She is ____ engineer. (a/an)", ["an"], "Vowel sound -> an."),
  ]),
  "test": _ex([
    ("fix", "Fix: I found error in log file.", ["I found an error in the log file.", "I found an error in the log."], "an error (first mention), the log file (specific)."),
    ("fill", "____ test we ran yesterday failed. (A/The)", ["the"], "Specific test -> the."),
  ]),
  "speaking": ["Describe your desk at work. Use a, an and the.",
               "Tell me about a bug you found. Mention it first, then refer to it again."]},
 "conditionals": {
  "title": "Conditionals (first and second)", "day": "thu", "errors": ["verb_tense", "grammar"],
  "rule": ["First conditional (real/likely): If + present simple, will + base verb.",
           "Second conditional (unreal/unlikely): If + past simple, would + base verb.",
           "Never use will after if in the first conditional."],
  "examples": ["If the test fails again, we will check the logs.", "If I had more time, I would automate this."],
  "guided": _ex([
    ("fill", "If the ECU ____ (not / respond), we will reset it.", ["does not respond", "doesn't respond"], "If + present simple."),
    ("fill", "If I ____ (have) more time, I would write more tests.", ["had"], "Second conditional: If + past simple."),
    ("fix", "Fix: If the build will fail, we will stop.", ["If the build fails, we will stop."], "No will after if in the first conditional."),
    ("fill", "If we found the cause, we ____ fix it quickly. (will/would)", ["would"], "Unreal/unlikely now -> would."),
  ]),
  "test": _ex([
    ("fix", "Fix: If it will rain tomorrow, we stay home.", ["If it rains tomorrow, we will stay home."], "If + present, will + base verb."),
    ("fill", "If I ____ (be) you, I would retest it.", ["were", "was"], "Second conditional: past form of be."),
  ]),
  "speaking": ["What will you do if the next test fails? Use the first conditional.",
               "What would you change at work if you could? Use the second conditional."]},
 "modals": {
  "title": "Modal verbs: can, could, should, must, might", "day": "thu", "errors": ["grammar", "collocation"],
  "rule": ["Modal + base verb, no -s, no to: 'She should check the log'.",
           "should = advice; must = strong obligation; might = possibility; could = polite request or possibility.",
           "Negative: should not, must not (forbidden), do not have to (not necessary)."],
  "examples": ["Could you send me the log?", "We should retest on Friday.", "It might be a timing issue."],
  "guided": _ex([
    ("fix", "Fix: She should to check the log.", ["She should check the log."], "Modal + base verb, no 'to'."),
    ("fill", "You ____ (must not / do not have to) skip the safety check. It is forbidden.", ["must not"], "Forbidden -> must not."),
    ("fix", "Fix: He cans reproduce the failure.", ["He can reproduce the failure."], "Modals have no -s."),
    ("fill", "____ you send me the report, please? (Could/Must)", ["could"], "Polite request -> could."),
  ]),
  "test": _ex([
    ("fix", "Fix: We must to finish today.", ["We must finish today."], "No 'to' after a modal."),
    ("fill", "It ____ be a software issue, but I am not sure. (might/must)", ["might"], "Possibility -> might."),
  ]),
  "speaking": ["Give a colleague advice about testing. Use should and could.",
               "Explain two rules at your workplace. Use must and must not."]},
 "prepositions": {
  "title": "Prepositions of time, place and common verbs", "day": "thu", "errors": ["preposition"],
  "rule": ["Time: at 10 a.m., on Monday, in March / in 2024.",
           "Place: at the office (point), in the lab (inside), on the bench (surface).",
           "No preposition after discuss, explain to someone, but: depend on, responsible for, wait for."],
  "examples": ["We meet on Monday at 9.", "We discussed the issue.", "The result depends on the temperature."],
  "guided": _ex([
    ("fill", "The meeting is ____ Friday. (at/on/in)", ["on"], "Days -> on."),
    ("fill", "We start ____ 9 a.m. (at/on/in)", ["at"], "Clock time -> at."),
    ("fix", "Fix: We discussed about the failure.", ["We discussed the failure."], "'Discuss' takes a direct object, no 'about'."),
    ("fill", "The result depends ____ the software version. (on/of)", ["on"], "depend on."),
  ]),
  "test": _ex([
    ("fill", "She is responsible ____ the test plan. (for/of)", ["for"], "responsible for."),
    ("fix", "Fix: I will explain you the problem.", ["I will explain the problem to you."], "explain something to someone."),
  ]),
  "speaking": ["Describe your week. Use at, on and in for times.",
               "Talk about what a colleague depends on or is responsible for."]},
}

TUE_POOL = [k for k, v in TOPICS.items() if v["day"] == "tue"]
THU_POOL = [k for k, v in TOPICS.items() if v["day"] == "thu"]
