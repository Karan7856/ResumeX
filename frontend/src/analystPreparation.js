const excel = ['Microsoft Support · Excel PivotTables', 'https://support.microsoft.com/en-us/excel/get-started/create-a-pivottable-to-analyze-worksheet-data']
const cleaning = ['Microsoft Learn · Prepare data for analysis', 'https://learn.microsoft.com/en-us/training/paths/prepare-data-power-bi/']
const sql = ['PostgreSQL tutorial · The SQL language', 'https://www.postgresql.org/docs/current/tutorial.html']
const reports = ['Microsoft Learn · Design effective reports', 'https://learn.microsoft.com/en-us/training/paths/power-bi-effective/']
const topic = (id, title, hours, basis, resource, check) => ({ id, title, hours, basis, resource, check })
const assignment = (title, hours, check, dashboard, analysis) => ({
  title, hours, check, reuse: { dashboard, analysis },
})

export const analystPreparation = {
  verifiedOn: '29 November 2026',
  industry: [
    ['Criteo · Business Intelligence Analyst Intern', 'https://careers.criteo.com/en/jobs/r21068/bi-analyst-intern/',
      'SQL joins, Excel pivots, data validation, reporting and BI dashboards. Python is listed as a bonus.'],
    ['SLB · Analytics internship', 'https://careers.slb.com/jobdescription.aspx?id=EF20777-en_US+1',
      'Cleaning and validation, Excel and Power BI reports, trend analysis, KPI definitions and presentation.'],
  ],
  exclusions: [
    'Python automation · Useful for some postings and still visible in the role profile. Excel, SQL and Power BI cover this core schedule and portfolio.',
    'Tableau and additional spreadsheet or database tools · Use one stack to practice the transferable skills.',
    'Machine learning, cloud pipelines and advanced DAX · Beyond the entry-level reporting project.',
  ],
  portfolio: 'Build a retail performance report from a public or synthetic dataset. Clean transactions in Power Query, reconcile results using PostgreSQL and Excel, build a Power BI dashboard and write a one-page decision brief.',
  interview: 'Practice a timed SQL join and aggregation, explain how you handled duplicates and nulls, then defend one KPI definition and walk through your dashboard.',
  modules: [
    { phase: 'Excel', topics: [
      topic('spreadsheets/excel', 'Excel tables, formulas and lookups', 8, 'Industry · Spreadsheet analysis and data manipulation', excel, 'Turn raw sales records into a table and check a lookup and a conditional total by hand.'),
      topic('spreadsheets/pivot-tables', 'PivotTables and reconciliation', 8, 'Industry · Excel reporting', excel, 'Summarize sales by region and reconcile the grand total with the input records.'),
    ] },
    { phase: 'Data cleaning', topics: [
      topic('cleaning/data-validation', 'Data types and validation rules', 6, 'Industry · Report accuracy', cleaning, 'Flag invalid dates, nonpositive quantities and unexpected category values.'),
      topic('cleaning/missing-values', 'Missing values and data-quality decisions', 6, 'Prerequisite · Trustworthy KPI totals', cleaning, 'Decide which missing values to keep or correct and document the impact on one metric.'),
      topic('cleaning/deduplication', 'Duplicate records and safe deduplication', 6, 'Prerequisite · Reliable totals and joins', cleaning, 'Choose a unique transaction key and identify duplicates without removing legitimate repeat purchases.'),
    ], assignment: assignment('Prepare a validated sales workbook', 6, 'Share a clean table, validation log and reconciled pivot summary.',
      { title: 'Audit the existing dashboard data', hours: 2, check: 'Check nulls and duplicates, then add a reconciliation note.' },
      { title: 'Audit the existing analysis dataset', hours: 2, check: 'Use the original data to verify null handling, duplicates and a reconciled total.' }) },
    { phase: 'SQL', topics: [
      topic('sql/sql', 'SQL SELECT, WHERE and CASE', 10, 'Industry · SQL for analysis', sql, 'Filter a transaction table and verify a CASE category from the source rows.'),
      topic('sql/join', 'SQL joins and row counts', 12, 'Industry · Joining related tables', sql, 'Use INNER and LEFT JOIN on sales and products and explain unmatched and multiplied rows.'),
      topic('sql/group-by', 'SQL aggregation and GROUP BY', 10, 'Prerequisite · Reproducible grouped metrics', sql, 'Calculate monthly revenue and order count. Reconcile one group with the workbook.'),
    ], assignment: assignment('Build a reusable SQL reporting dataset', 6, 'Save the query scripts and a row-count and revenue reconciliation.',
      { title: 'Add a reproducible SQL check to the dashboard project', hours: 3, check: 'Reconcile one metric independently and document join and aggregation checks.' },
      { title: 'Add SQL validation to your existing analysis', hours: 4, check: 'Use the project data to check one join and reproduce a grouped regional metric.' }) },
    { phase: 'Data analysis', topics: [
      topic('analysis/kpi', 'KPI definitions and denominators', 8, 'Industry · Tracking business KPIs', reports, 'Define net revenue and average order value, including returns, time grain and denominator.'),
      topic('analysis/trend-analysis', 'Trend, variance and driver analysis', 8, 'Industry · Trend analysis and business insights', reports, 'Explain a monthly change using product or regional segments and state one analysis limitation.'),
    ] },
    { phase: 'Power BI', topics: [
      topic('dashboards/power-bi', 'Power BI Desktop, relationships and DAX measures', 12, 'Industry · BI reporting and data modeling', reports, 'Connect sales and product tables and validate one DAX measure against the SQL output.'),
      topic('dashboards/dashboards', 'Dashboard design and data storytelling', 12, 'Industry · Dashboards and stakeholder reporting', reports, 'Build a readable report with KPI cards, a trend and a segment view.'),
      topic('dashboards/filters', 'Filters and slicer behavior', 8, 'Prerequisite · Interactive reporting with correct totals', reports, 'Test single and multiple slicer selections and reconcile one filtered KPI.'),
    ], assignment: assignment('Build a Power BI sales dashboard prototype', 6, 'Show the report, a filter test and a short explanation of the biggest sales change.',
      { title: 'Test the existing dashboard', hours: 2, check: 'Test slicers and reconcile a filtered DAX metric against its source.' },
      { title: 'Extend your existing analysis with a Power BI report', hours: 6, check: 'Bring a verified regional trend into Power BI, then build a measure and verify a slicer.' }) },
    { phase: 'Portfolio and interview preparation',
      assignment: assignment('Polish the retail performance portfolio project', 18, 'Publish the dashboard, SQL scripts, metric definitions, reconciliation and a one-page recommendation.',
      { title: 'Polish your existing dashboard for your portfolio', hours: 7, check: 'Document sources, model relationships, KPI definitions, refresh steps, checks and a decision brief.' },
      { title: 'Polish your existing analysis for the portfolio', hours: 8, check: 'Publish the original findings, new BI evidence, reproducible SQL checks and a decision brief.' }) },
    { phase: 'Portfolio and interview preparation',
      assignment: assignment('Revise and rehearse an analyst interview', 10, 'Complete a timed SQL exercise, explain a data-quality decision and deliver a five-minute stakeholder walkthrough.',
      { title: 'Practice interviewing with your existing dashboard', hours: 6, check: 'Complete a timed SQL task and explain a DAX measure, a quality issue and a business recommendation.' },
      { title: 'Practice interviewing with your existing analysis', hours: 6, check: 'Explain a cleaning decision, a regional trend and its limitations, and solve a timed SQL task.' }) },
  ],
}
