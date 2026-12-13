# How VisionMap AI works

*Understand Better. Teach Smarter. Improve Together.*

VisionMap AI collects short anonymous surveys from students after a lesson. The app counts the answers and turns them into percentages and charts. An AI then explains those numbers in plain English for the school and the teacher. The goal is to help teachers improve, not to rank or punish them.

## 1. Roles and permissions

| Role | Can do | Cannot do |
|---|---|---|
| **Admin (School Administration)** | Manage students, parents, teachers and classes. Create, publish, close, reopen, archive, restore and delete surveys. Review the AI analyses and send each one to the right teacher. Send messages, read the Messages inbox, handle help and password requests, and change settings. | See which student gave which answer. Answers are stored without names. |
| **Teacher** | See grouped results and AI reports for their **own** surveys and classes. Write action plans, answer help requests sent to them, and message their own classes. | See individual answers or student identities. See other teachers' surveys or classes. Results of groups smaller than 5 are hidden. |
| **Student** | Answer the surveys of their class once. **Exception:** while the survey is still open, replace their own answers with the private answer code (the server checks the code; the form opens empty). Send help requests (edit/delete only while New). Read their messages. Write to the School Administration. | See other students' data. Submit the same survey twice. See their old answers again. |
| **Parent** | See their linked child's survey participation (completed, pending or closed), grouped class results (5 or more answers), the support plans the school shares, and the school's messages. Write to the School Administration (one answer; edit/delete until read). | See any other child, or any questions or answers. |

**How permissions are enforced.** Every rule is checked by the application's Python functions on the server, not only by hiding buttons:

- **Who you are always comes from the server-side login session** (Streamlit keeps `session_state` on the server). The app has no web addresses with ids in them, so nobody can reach another person's data by changing a URL.
- Every Admin-only function (accounts, passwords, password safe, classes, settings, surveys, messages, plan visibility) first checks that the session is the logged-in Admin (`require_host`), and refuses otherwise.
- A teacher can only add a plan to their own survey, only write to their own classes, and only change or delete their own messages.
- A parent is refused if they change the child id.
- A student can only edit or delete their own requests and messages.
- These checks are covered by automatic tests (`tests/test_security.py`, `tests/test_student.py`, `tests/test_demo_flow.py`).

**Passwords.** Logins are checked with salted **PBKDF2** hashes. In addition (a decision of 6 Dec), every password made by the school is also kept **encrypted** (Fernet/AES) for the Admin's **Password safe**:

- The safe opens only after the Admin types the Admin password again, and every opening is written to the Access Logs.
- The encryption key is in `secrets.toml`, which is never uploaded to GitHub; the database alone shows no password.
- **Demo accounts:** their passwords are made by the demo builder and can be looked up in the same Password safe. They are never shown in messages.

## 2. Survey life cycle

1. **Draft.** The Admin builds the survey in 3 steps: details, questions, review.
   - There are 5 ready-made templates, and questions can come from the question bank.
   - A survey has at most 10 questions.
   - The standard question *"How well did you understand this lesson?"* (**Fully understood / Partially understood / Did not understand**) is always question 1 and counts towards the 10.
   - **Question bank:** ready questions in categories (understanding, clarity, examples, revision and exams …). The Admin can add, edit or switch questions off; custom questions can also be written.
2. **Active (published).** Students in the chosen classes answer until the deadline.
   - **Only Draft surveys can be edited.** Once a survey is published it is locked: no edit (also no change of subject or teacher), and while it is Active no delete either. The ✏️ icon is disabled with the tooltip *"Locked: only Draft surveys can be edited. This survey was already sent to students."* The server refuses the same.
   - **After submitting, a student never sees their answers again** and cannot submit twice.
   - **One deliberate exception:** while the survey is still open, a student can *replace* their answers.
     - They press ✏️ Edit and type the private answer code they got after submitting.
     - The server checks that the code belongs to this survey and that the survey is open.
     - The form opens **empty**, so old answers are never shown. The new answers replace the old ones in the same anonymous row.
3. **Closed.** No new answers are accepted. The final AI analysis is made automatically. Only now can the AI report be sent to the teacher.
4. **Reopen.** This needs a new deadline in the future. Students who already answered cannot answer again.
5. **Archived → Restore** (back to Draft) **or Permanent delete.**
   - Delete asks for confirmation and shows how many questions, responses, analyses and sent reports will be removed.

## 3. Privacy and anonymity

- **Who answered** and **what was answered** are stored in two separate tables. They have no link to each other.
- An answer row has no name and no student id. It only has the survey, class, subject, teacher, the **week** (the Monday of the week, never the exact day) and a hashed private answer code. Keeping only the week means an answer can never be matched with the time a student submitted. Answer ids are random, so their order cannot be matched either.
- Results for groups of **fewer than 5** responses are hidden.
- Teachers only see grouped numbers and AI summaries.
- **Nobody opens single anonymous answers in the app, not even the Admin** (decision of 9 Dec). Everyone sees only grouped results; written answers are only summarised by the AI.
- Help requests and messages never contain survey answers. Students are reminded not to write passwords or personal data.
- **Messages between a teacher and their students, or between a teacher and parents, stay private.** The Admin does not see them. A parent can write only to the teachers of their own child's class; a teacher only to students and parents of their own classes (checked on the server). The Admin sees only:
  - the messages it sent itself,
  - the messages students and teachers write to the School Administration (Messages → Inbox).
- A help request deleted by a student also disappears for the Admin and the teacher.

## 3b. Editing and deleting: who sees what

**Help requests**

| Action | What the other side sees |
|---|---|
| A student sends a request | **New** |
| The Admin (or the teacher) opens it | **In Progress** (automatically) |
| The Admin (or the teacher) answers it | **Resolved** (automatically) |
| The student edits it (only while New) | The Admin or teacher sees **"✎ Edited"**. The New counter does not go up. |
| A student deletes a request (only while New) | It disappears for the Admin and the teacher. |
| In Progress / Resolved / Closed request | Locked: the student cannot edit or delete it. It stays in the history. |
| The Admin or teacher changes the status | The student gets a short message linked to the request: "Your help request … is now Resolved." |
| **Closed** | Made by the Admin (✕ "Close request" icon, or Status → Closed) or by the teacher (Status → Closed). It means "finished without (more) answer". The student sees **✕ CLOSED** in the corner of the request and gets a "Status update" message. A closed request cannot be answered, edited or deleted. (When a student deletes a New request it is also stored as closed, but it disappears for everyone.) |

**One question, one answer** (like My Educare): each help request and each message to the School Administration gets
**one** answer. After that the answer icon is locked (the server refuses a second answer). For a new question the
student sends a new request. There is no "Waiting for response" status any more.

**Messages from the Admin**

| Action | What students, teachers and parents see |
|---|---|
| The Admin edits a message (only until someone has read it) | It is marked **"✎ Edited"**. |
| The Admin deletes a message (only until someone has read it) | The text disappears. They only see: "This message was deleted by the School Administration." |
| Someone has already read it | Locked: it can no longer be edited or deleted. |

**Messages to the School Administration**

| Action | Result |
|---|---|
| The writer edits or deletes it | Only until the Admin has read it. The Admin sees **"✎ Edited"**. |
| The Admin answers it | Once only. The Inbox shows **"↩ ANSWERED"** and the answer icon is locked. |
| The Admin deletes it from the Inbox | The writer sees it as **"Closed by the School Administration"**. |

- All these rules are checked on the server.
- Important changes are written to the Access Logs, without the message text.

**Inbox and History (Admin).** Teacher Reports AI, Help Requests, Password Requests and Messages all work the same way:

- **Inbox** shows what came in today and everything that still waits for the Admin (for example New help requests,
  Pending password requests, reports Ready to review, unread messages).
- **History** shows everything, with a **Period** filter (Today, This week, This month, All time) and **Sort by**
  (Newest first / Oldest first).
- Messages has three tabs: Inbox, Inbox History (all messages received) and Sent Messages.
- The **Student panel** works the same way: Notifications, Messages (Inbox · History · Sent Messages) and Help Request
  each have Inbox and History, with the same Period and Sort by menus.
- The **Teacher panel** too: Notifications, Messages (Inbox · History · Sent Messages) and Help Requests. A teacher can
  change or delete a message to students only until a student has read it.
- The **Parent panel** too (13 Dec): Dashboard, Surveys, Class Overview, Support Plans, Notifications and Messages
  (Inbox · History · Sent Messages), the same tables, windows and Dark mode. No email switch any more.
- **Password requests:** the person gets a notification when the Admin approves, rejects or closes the request
  (never with a password in it).

**Teacher reports and password requests** change status by themselves:

- **Teacher reports (Teacher Reports AI):** Analysis pending → Ready to review (AI finished) → Reviewed (the Admin opened it) → Sent to Teacher (only after the survey closed; cannot be sent twice) → Read by Teacher (when the teacher opens it).
- **Messages:** Sent → Read, saved **per recipient** (one recipient reading never marks it read for the others). Inbox, History, the message window and the status table read the same records.
- **Overview windows:** one shared box design in every panel (From, Sent to, Received/Created at, Last updated, Category, Priority, Status, and "Edited by" only after a real edit). Never used for anonymous survey answers.
- **Password requests:** Pending → Approved (new password made) → Completed (the person was told) or Rejected.

## 3c. Comparisons, action plans and display

- **Classes and grade levels are compared, never teachers.** Analytics shows a class comparison (1A, 1B …) and a **grade level comparison** (1st–4th grade, e.g. 1st grade = 1A + 1B). Both use the same standard question and the same three answers. Groups under 5 responses are hidden.
- **There is no combined teacher score and no teacher ranking.**
- **Sharing an action plan with parents:** in the Admin's Action plan window, "Visible to Parent" (default: Not shared). When shared, parents of the survey's classes see the plan text and the survey, never the teacher's name. Only the Admin can change this (server check).
- **Parent → Class Overview:** only their own child's participation and activity, and the grouped results of the child's own class (understanding by subject, progress by week or month, groups under 5 hidden), plus an AI summary made the same way as the teacher's (the charts work without AI). The class comes from the parent ↔ child link on the server.
- **Teacher action plans** are written for an AI report the Admin sent to that teacher (Notifications → 🎯), for the teacher's own survey only, and go to the **School Administration** (Admin: Messages → Inbox, "ACTION PLAN"). Like a message, the teacher can edit or delete a plan only until the Admin has read it. Parents see a plan only if the Admin marks it **"Visible to parents"**, and only for their child's class.
- **Teacher panel:** My Surveys shows only Active and Closed surveys (never Draft or Archived), sortable by every column. The Dashboard has an **AI summary** card: based only on numbers the app calculated for the same standard question, with the number of responses, no score or ranking; under 5 responses it says "not enough responses"; if the AI is off, the rest of the dashboard still works. A teacher can **Close** a help request that is In Progress or Resolved (the student is told; written to the log without text).
- **Start page and forms:** every panel always opens on its **Dashboard** (after login too). Empty required fields block a form and show **"Fill the blanks"** with the empty fields framed in red.
- **Dark mode:** one Dark / Light mode button in every panel (Admin, Teacher, Student, Parent). Each person's choice is saved.

## 4. Automatic AI analysis

- **The app computes every number. The AI never invents data;** it only explains numbers it is given.
- **What is sent to the AI:** the survey title, subject and topic, the statistics the app calculated (counts and percentages), and the **anonymous free-text answers** (at most 60 per question, without names, usernames or ids). Free text **is** sent, so students are warned not to write personal information. The AI is an outside service (Groq API).
- A survey is analysed automatically when **all** of these are true:
  - it has at least 5 responses,
  - its answers changed since the last analysis (a fingerprint of the answers works as a cache, so the same data is never analysed twice),
  - the last analysis is at least **1 minute** old: while students are answering, the analysis is refreshed about every minute.
- When a survey closes, a final analysis is made the same way.
- The survey page shows **"Last updated"** and a status: up to date, waiting, analysing or error.
- The Admin reviews each analysis and sends it to **only that survey's teacher**. The teacher reads it inside the app (Notifications).
- **Send to Teacher** (in Surveys and in Notifications → Teacher Reports AI, the same button and the same server function) works only when the survey is **closed**, so the teacher gets the final results, and only **once** per survey (also blocked by the database). "Sent to Teacher" is saved only after the message was really created. Newer analyses after sending are kept for the Admin as newer versions; the sent report never changes.
- **Admin screens:** AI Insights contains only the **AI Assistant**. Surveys → row icons: 👁 Overview (own window), ✨ AI Report (the report + the survey's result charts), ➤ Send to Teacher, then Close/Reopen/Publish, Archive, Edit, Delete. Class and grade level comparison: Analytics.
- **If the AI is off or fails,** surveys, statistics, charts and the rest of the app keep working, and a message explains what happened.
- The AI model is accessed through the Groq API. The key is kept in a secrets file that is never uploaded to GitHub.

## 5. Logging

The audit log records important actions without storing message text or answers. Examples:

- publish, close and delete of surveys,
- sending an AI report,
- editing or deleting a message,
- password resets,
- opening the password safe.

The Admin can filter these entries in **Access Logs**.

## 6. Demo mode

- For the competition, the Admin can press **Build competition demo** in Settings → School.
  - It creates clearly labelled **sample** students, teachers, parents, surveys and answers.
  - It first makes one backup of the database.
- A banner tells everyone that the data is demo data and not real student feedback.
- Demo emails use `example.com`.

## 6b. Jury QA pass (13 Dec)

- **Tests.** Four automatic test files check the rules on a copy of the database: `test_security`, `test_student`, `test_demo_flow` and `test_qa_jury` (database integrity, forged ids, report and plan flows).
- **Admin-only lists.** Deletion history, access log, parent lists, all accounts, saved survey forms, password requests, sent messages, the teacher report table and all action plans are refused on the server unless the Admin is logged in.
- **One action plan per report.** A teacher writes one plan per AI report. It can be changed in Action Plans until the Admin reads it.
- **Difficult topics.** Teachers and the Admin see a difficult topic only when at least 2 students wrote it, so one student's own words are never shown.
- **Phones.** On a phone the row tables scroll sideways instead of squeezing the columns.
- **AI text check.** The app checks every AI analysis before saving it: if the AI copied 5 or more words in a row from a student's written answer, those words are replaced with "[a student comment, not shown word for word]".

## 7. Known limits (honest answers for the jury)

- **Prototype scale.** It runs on one computer with SQLite. A school-wide version would move to a hosted database (for example Supabase) with real login sessions.
- **Small classes.** The 5-response privacy rule means a small class may not get detailed results.
- **AI quality.** The AI can make mistakes in wording. Because the numbers come from the app, a wrong AI sentence cannot change the statistics.
- **No email.** The app sends no email: reports, messages and password answers are delivered inside the app.
- **No PDF reports.** Teacher reports are read in the app. Admin tables (lists of students, requests, etc.) can still be exported as CSV or PDF.
- **No integrations.** Integration with My Educare or e-Dnevnik is a future idea and needs official API access.
- **Anonymity depends on the student.** If a student writes personal information in a free-text answer, the app cannot fully prevent it. Students are warned not to.
