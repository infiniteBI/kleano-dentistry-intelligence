Project Overview & Business Story


What this project is : 
The Kleano Dentistry Revenue Intelligence Platform is a full-stack data portfolio project built on a synthetic dental clinic dataset spanning 11 clinics across NY, MA, and CT from 2024–2026. It demonstrates end-to-end data skills across three tracks in a single GitHub repository — making it suitable for Data Analyst, Analytics Engineer, and Data Scientist job applications simultaneously.


The business problem:
Kleano  Dental groups lose revenue in two measurable places. Frame every piece of analysis around these:




Problem 
	Business impact 
	Project answer 
	No-shows
	Empty chair = zero revenue
	A 15% no-show rate at 35 appts/day = 5 lost slots daily per clinic.
Predict no-shows before they happen. Quantify recovery value.
	Claim denials
	Denied claims delay cash flow 30–90 days. Re-submissions cost staff time.
	Find denial patterns by carrier, procedure, clinic. Flag risky claims pre-submission.
	

Layer 1 — Analytics Engineering with dbt 
This layer transforms your raw Postgres tables into clean, tested, documented data models.
Tools / Library required : 
dbt-core    -    dbt-postgres   -     PostgreSQL 15+     -    DBeaver / psql     -     Git + GitHub       -    VS Code 


Layer 2 — Data Analysis (SQL + Python)
Three Jupyter notebooks, each answering one business question from start to finish. Each notebook follows the
same structure: business question fi SQL query via dbt mart fi Python visualization fi written
recommendation. This is where your real work queries live


Tools / Library required : 
pandas    -    sqlalchemy   -     matplotlib / seaborn     -    plotly    -     jupyter       -    VS Code                 -          Power BI


Notebook 1 — No-show analysis
Business question: Which patient and appointment factors drive no-shows, and what is the revenue impact per clinic?