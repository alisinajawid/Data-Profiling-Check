# Demo script (about 7 minutes)

File to use: `evaluation/fixtures/messy_customers.csv` (42 rows, invented data).

| # | Do this | Say this |
|---|---|---|
| 1 | Open http://localhost:3000 | "Tidyset finds what is wrong with a spreadsheet and helps you fix it safely." |
| 2 | **Log in**, then **Continue with Google** | "No passwords. Each user sees only their own files." |
| 3 | **Upload a file**, choose `messy_customers.csv`, **Upload and check** | "The checks are ordinary code, not AI, so the results are repeatable." |
| 4 | **Overview**: hover over a red cell | "Every problem has a row and a reason. There is no mystery score." |
| 5 | **Ask about this data**: `Which column needs the most work?` | "The AI sees only a masked summary, never the file." |
| 6 | **Clean**: type `Remove empty rows, trim spaces and make all signup dates YYYY-MM-DD`, then **Make a plan** | "The AI only proposes steps. Code checks them before I see them." |
| 7 | Scroll through the preview, tick the box, **Approve and apply** | "Two rows would be removed, so it asks me to confirm. Nothing changes without approval." |
| 8 | Preview and approve the remaining **Suggested fixes**, ending with the one for `amount` | "The problem count goes from 2 to 0." |
| 9 | **History**: show the versions, then save the steps as `Monthly clean` | "Version 1 is always the original. Next month I can replay these steps." |
| 10 | **Data**: click **Original**, then **Cleaned**, then **Download Excel** | "This is before, this is after, and here is the clean file." |

**To show the safety rules:** in step 6, first type `Delete all the rows`. The app gives no plan and explains why.

## Results to mention

- 402 automated backend tests pass.
- 30 cleaning requests on each of two models: 100% valid plans, 100% could be run, 87% matched the reference plan.
- 100,000 rows are checked in about 1.5 seconds.

## If something goes wrong

- **The AI is slow or busy:** wait up to 15 seconds. If Groq is busy, Gemini answers. The suggested fixes work without AI.
- **"Server connected" is not green:** restart the backend terminal.
- **A file says its working copy has expired:** copies last 24 hours. Upload it again.
- **No internet:** sign-in, the database and the AI all need it. Have a phone hotspot ready.
