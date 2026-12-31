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
A set of multiple-choice questions about a stage, asked when the learner finishes it. The score does not block progress.
_Avoid_: Test, exam

**Tutor**:
An AI that teaches a course by asking questions. The course's tutor skill, or the text the `tutor` command prints, tells it how.
_Avoid_: Assistant, coach, bot

**Course card**:
The file in the tutor skill that tells the tutor about one course: its command, its check and its closed files.
_Avoid_: Config, profile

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
What the engine remembers about one learner in one course: the current item, and which items are finished, verified or skipped.
_Avoid_: State, history, score
