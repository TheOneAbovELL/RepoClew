# Working in one project with other people

A project belongs to the account that made it. Its owner can let others in: on the projects page, open the menu of the project and choose **Share with people**.

| Role | May |
| --- | --- |
| Reader | Read everything, ask, learn, keep notes and tours of their own |
| Editor | Also import and update repositories, write documents, share notes and tours, write reasons and rules |
| Owner | Also rename and delete, switch AI on, invite, change roles and remove people |

**Inviting.** Choose a role and make a link. Send it yourself. It works once, for seven days, and is not shown again. Whoever opens it signs in or makes an account, sees whose project it is, and joins. An open invitation can be taken back.

**What stays private.** Conversations with the assistant, learning progress, places where somebody was, and notes and tours that are not marked as shared.

**Leaving.** Everybody can leave. When somebody is removed, access ends at once. What they shared stays with their name.

**AI.** Only the owner switches it on for a repository. Other members then use the provider of the server. A provider with a key of their own never receives code of a project that is not theirs.

## Reasons

Code shows what happens and rarely why. Editors can write the reason down under "Why it exists". It is shown first there, marked with the name and the date, and never mixed with what the analysis found. It stays with the function when lines move, and says so when the code was changed later.

## Rules

Under Architecture, **Rules**, editors write which part may rely on which: "pages must not rely on the database", "the core may rely only on itself", "no circles in this folder". Every version is checked, and each broken rule lists the lines. A dependency that is made while the program runs is not seen.
