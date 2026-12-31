# Glossary

Terms shared by the engine and every course that uses it.

**Course**:
One subject taught from start to finish in the learner's terminal, made of stages.
_Avoid_: Track, module

**Stage**:
An ordered group of items inside a course, about one theme.
_Avoid_: Chapter, unit, section

**Item**:
One step of a course: a lesson or an exercise. It has an id that never changes meaning.
_Avoid_: Step, page

**Lesson**:
A page the learner reads. It explains one idea.
_Avoid_: Article, tutorial

**Exercise**:
Work the learner does until the verifier passes it, or skips.
_Avoid_: Task, assignment, lab

**Hint**:
Help for one exercise, given in order from a nudge to the full answer.
_Avoid_: Tip, solution

**Quiz**:
A set of multiple-choice questions about a stage, asked when the learner finishes it. A wrong pick gets one more try. The score counts answers that are right at the first try, and does not block progress.
_Avoid_: Test, exam

**Review question**:
A quiz question from an earlier stage, asked again at the end of a later one. The questions the learner missed come first.
_Avoid_: Repeat, flashcard

**Mastery map**:
One level from 0 to 5 for each stage, earned from passed exercises and quiz answers. A level needs the one below it.
_Avoid_: Scoreboard, leaderboard, badges

**Final check**:
One mixed quiz of up to 20 questions from all stages, taken when the learner chooses. It does not block the certificate.
_Avoid_: Exam, final test

**Placement test**:
Up to 5 questions, offered after the first stage in a course that turns it on, to let a learner start at a later stage.
_Avoid_: Entry test, assessment

**Verifier**:
The part of a course that decides whether an exercise passes, and says what is wrong when it does not.
_Avoid_: Checker, grader, validator

**Engine**:
The program every course shares. It knows how to run a course and nothing about any subject.
_Avoid_: Framework, template, CLI

**Hook**:
A fixed point where the engine lets a course add its own behaviour.
_Avoid_: Plugin, callback, extension

**Progress**:
What the engine remembers about one learner in one course: the current item, which items are finished, verified or skipped, every quiz answer and the score of each final check.
_Avoid_: State, history, score
