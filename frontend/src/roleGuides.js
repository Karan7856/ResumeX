export const roleGuides = {
  'ai-ml:applied-ai': [
    'You help a product do something useful with an AI model. You choose where the model fits, decide what information it needs, and design what happens when its answer is wrong.',
    'For a support team, you could add a button that drafts a reply to a complaint. You would test it on past complaints and let staff edit the draft before sending it.',
  ],
  'ai-ml:rag': [
    'You build tools that answer questions using a collection of documents. You break long documents into searchable passages, find the passages relevant to a question, and give them to a language model to write an answer.',
    'A student asks whether an internship counts for course credit. Your tool finds the rule in the current handbook, answers in everyday language, and links to the paragraph the student can check.',
  ],
  'ai-ml:agents': [
    'You build assistants that can take several steps to finish a task. You decide which tools an assistant can use, when it should ask for permission, and how it should recover if a step fails.',
    'For a scheduling assistant, you might connect a calendar, find a free time, and ask the user to confirm before sending an invitation. You also test what happens if someone books that time first.',
  ],
  'ai-ml:nlp': [
    'You teach software to work with written language. You collect examples of how people phrase things, label what those examples mean, and check whether the system understands new messages.',
    'You could build a tool that sends billing questions to the billing team. If it sends “I was charged twice” to technical support, you investigate the mistake and test a fix on other messages.',
  ],
  'ai-ml:voice': [
    'You build software that listens to speech or speaks back. You work with recordings, check which words the system hears incorrectly, and improve how it handles accents, background noise, and interruptions.',
    'For a meeting app, you might deliver a transcript that shows who spoke and when. You compare it with a human transcript to find missed words and places where the app mixed up speakers.',
  ],
  'ai-ml:vision': [
    'You help software recognize things in images or video. You label examples, train a model to spot the features that matter, and test how its predictions change with lighting, camera angle, or movement.',
    'On a packing line, your tool could flag bottles with missing caps. You test it on new footage and count both the missing caps it overlooked and the good bottles it flagged.',
  ],
  'ai-ml:ml': [
    'You build systems that learn patterns from past examples and make predictions on new ones. You prepare the data, compare models, test their mistakes, and make the chosen model available to an application.',
    'A shop wants to know how much bread to order tomorrow. You could train a model on past sales, compare its predictions with a simple weekly average, and deliver a daily forecast.',
  ],
  'ai-ml:mlops': [
    'You keep machine learning models running reliably after people start using them. You automate releases, record which model version is live, and set up checks for failures or declining prediction quality.',
    'When a shop updates its demand forecast, you could test the new model on a small share of orders first. Your release process alerts the team if errors rise and lets them restore the previous version.',
  ],
  'full-stack': [
    'You build a complete feature across the screen, the service behind it, and the database. You connect these pieces and test the whole journey from the first click to the saved result.',
    'For a campus booking app, you could build the room picker, check whether the room is free, save the booking, and show a confirmation. You also handle two students trying to book the same slot.',
  ],
  backend: [
    'You build the services behind an app. When a screen requests information or submits a change, your code checks who is allowed to do it, applies the rules, and reads or updates the stored records.',
    'In an online shop, you might build the service that reserves stock when a customer orders. You test what happens when stock runs out or the customer clicks the order button twice.',
  ],
  frontend: [
    'You build the parts of a website or app that people see and interact with. You turn designs into working screens, connect them to data, and make sure people can use them on different devices and with a keyboard.',
    'For a placement portal, you could build a searchable list of openings. Your screen shows when results are loading, explains when no jobs match, and keeps the application button usable on a small phone.',
  ],
  sales: [
    'You find people who might benefit from a product and help them decide whether to buy it. You ask about their needs, demonstrate relevant features, follow up, and record what each customer agreed to do next.',
    'If you sell attendance software to colleges, you might call a placement officer, learn how they track students, and arrange a demonstration. Afterward you send a proposal and agree on a date to discuss it.',
  ],
  qa: [
    'You check whether software works the way users expect. You design realistic tests, try situations that might break a feature, and give developers clear steps to reproduce problems. You can automate checks the team repeats often.',
    'Before a registration form goes live, you could test valid applications, missing fields, and double submissions. If one click creates two records, you document the bug and verify the fix before release.',
  ],
  'data-scientist': [
    'You use data to investigate a question or predict an outcome. You decide what evidence would answer the question, clean the records, compare explanations or models, and tell the team how much confidence to place in the result.',
    'A subscription team wants to identify customers likely to cancel. You might build a prediction from past usage, test it on a later month, and explain how many customers an outreach campaign would correctly identify.',
  ],
  'data-analyst': [
    'You help a team understand what happened and where to act. You ask which decision they need to make, combine the relevant records, check the numbers, and explain the result in a report or dashboard.',
    'If sales fell last month, you could compare stores, products, and order sizes. You might discover that one region received fewer orders, giving its manager a specific place to investigate.',
  ],
  'data-engineer': [
    'You make sure reliable data reaches the people who use it. You build repeatable processes that collect records from different systems, put them into a consistent format, and flag incomplete or duplicate entries.',
    'A retailer needs a sales report every morning. You could combine online and shop orders overnight, handle refunds, and alert the team if a store file is late so yesterday’s total is clearly marked incomplete.',
  ],
  'cloud-devops': [
    'You help teams release software and keep it available. You set up the computers and services an app runs on, automate the steps for publishing updates, and monitor signs that users are experiencing problems.',
    'Before placement registration opens, you might test whether the portal can handle a rush of students. You set up alerts for slow requests and a way to restore the previous release if an update fails.',
  ],
}
