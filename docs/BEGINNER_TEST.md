# Testing with five real beginners

Everything so far was judged by rules, scripts and its makers. This test answers the question that they cannot: does somebody who has never programmed understand a program with RepoClew?

## Before

- **Five people**, one at a time, 45 minutes each: two who have never programmed, two who are learning, one who programs but works in another field. No colleagues who know the product.
- A computer with RepoClew running (`uvx --from <the package> repoclew`), a fresh account for each person, the sample repository open. The level is set to **New** for the first two, **Learning** for the next two, **Working** for the last.
- Paper, a clock, and permission to take notes. Record the screen only if the person agrees.
- Say this and nothing more: "We are testing the program, not you. Please say aloud what you think. I will not help, but I will write down where the program fails."

## Tasks

Read each task aloud. Do not explain a word of it. Stop a task after the time given.

| | Task | Time | It worked when the person |
| --- | --- | --- | --- |
| 1 | "What is this program for? Tell me in your own words." | 5 min | names books or a shop, and that people order something |
| 2 | "Somebody orders a book. What happens then, from the click to the end?" | 8 min | names at least three steps in the right order (a page sends something, a check, something is stored) |
| 3 | "Find the place where the price of an order is worked out." | 6 min | has the function open |
| 4 | "What does this line do?" (point to the loop that adds up the prices) | 4 min | says that the prices are added one after the other |
| 5 | "What is a database, and what does this program use it for?" | 4 min | says that things are kept there, and names one |
| 6 | "What would happen if we deleted this function?" (the one from task 3) | 5 min | names something that would stop working |
| 7 | "The program says 'likely' somewhere. What does that mean?" | 2 min | says that it is not certain |

Then ask three questions, and write down the exact words:

1. What was the most confusing moment?
2. Which word did you not understand?
3. What would you tell a friend about this program?

## What to write down

For each task: worked without help, worked after a detour, or did not work; the time; the page the person was on when they got stuck; the words they said. One sheet for each person:

```
Person:        Level:        Date:
Task   result (yes / detour / no)   minutes   stuck on page   said
1
2
...
Words not understood:
Most confusing moment:
```

## What the result means

- **A task fails for two or more people:** the page is at fault, not the people. Change it before anything new is built.
- **The same word is not understood twice:** replace it, or explain it where it first stands.
- **Tasks 1, 2 and 4 work for at least four of five:** the promise "from zero" holds for this sample. Repeat it with a repository of their own choice.
- **Tasks 1 or 2 fail for one of the two who never programmed:** watch the recording of that minute first. It is worth more than any number here.

Do not explain anything until the last question is answered. After that, show the person whatever they want to see.
