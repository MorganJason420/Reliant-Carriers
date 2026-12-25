// The words on the public pages. Only describe what the app does today: planned things go in "roadmap".
export const TRIAL_DAYS = 14;

export const features = [
  {
    slug: 'operations-agent', icon: 'agent', name: 'Operations Agent',
    title: 'It finds the problem and prepares the fix. You decide.',
    summary: 'Late trips, held trucks, old papers and missing invoices, each with a fix ready to approve.',
    description: 'An operations agent for trucking companies. It finds late trips, held trucks, expired papers and missing invoices, and prepares a fix to approve.',
    problem: 'Most software shows you a red light and leaves the work to you. Someone still has to notice it, look up the details and write the message.',
    points: [
      ['Messages, already written', 'For a late trip, a held truck or an unpaid invoice. Change the words if you like.'],
      ['Another truck', 'If papers run out before a trip ends, it looks for a free truck with valid ones.'],
      ['Invoices nobody made', 'It prepares the invoice for a completed trip, with the waiting fee.'],
      ['Trips that lost money', 'It shows owners the loss, and the biggest cost behind it.'],
      ['Nothing without you', 'Each fix waits until a person approves or dismisses it.'],
      ['A record of decisions', 'See what was suggested, who decided, and when.'],
    ],
    steps: ['The agent checks your records.', 'It explains the problem and prepares a fix.', 'You approve, change or dismiss it.', 'The decision is saved.'],
    note: 'The agent follows fixed rules, not AI. It does not send messages itself: they open in your own WhatsApp or email.',
  },
  {
    slug: 'trips', icon: 'trips', name: 'Trip management',
    title: 'Plan a trip once. Everyone sees the same one.',
    summary: 'Towns, times, truck, drivers, client and cargo in one record that the office and the cab share.',
    description: 'Plan truck trips with towns, times, drivers, client and cargo in one shared record. Warnings show clashes before a truck leaves.',
    problem: 'A trip planned over calls and messages is easy to get wrong. The driver has one time, the office another, and the client is waiting.',
    points: [
      ['Pick real towns', 'Search towns across the world. Your own country comes first.'],
      ['Give it a crew', 'Choose a driver, an optional co-driver, a truck and a client.'],
      ['List the cargo', 'Add each item with its quantity, weight and notes.'],
      ['See clashes early', 'The app warns you if a driver or truck is already on another trip at that time.'],
      ['Check the papers', 'You are warned when a licence or truck paper runs out before the trip ends.'],
      ['Follow it on a map', 'See the pickup, the drop-off and where the driver last recorded their duty.'],
    ],
    steps: ['The office creates the trip.', 'The driver gets a notification and opens it.', 'Duty and fuel are added on the road.', 'The full record stays with the trip.'],
    note: 'The map shows the last place a driver recorded. It is not live tracking.',
  },
  {
    slug: 'driving-hours', icon: 'clock', name: 'Driving hours and duty log',
    title: 'Drivers always know how long they can still drive',
    summary: 'One tap records driving, work or rest. A gauge shows the time left under USA, Europe or Kenya limits.',
    description: 'A simple driver duty log with driving time left under standard USA, Europe and Kenya limits, on any phone or computer.',
    problem: 'Counting hours by hand at the end of a long day leads to mistakes, tired drivers and fines.',
    points: [
      ['Four clear buttons', 'Off duty, sleeper berth, driving, and on duty but not driving.'],
      ['One gauge to watch', 'It shows whichever limit the driver will reach first.'],
      ['The right rules', 'The limits follow the country where the truck is registered.'],
      ['Day by day', 'Look back at any day on a trip as a simple chart.'],
      ['The office sees it too', 'Dispatchers see who is driving and how long they have left.'],
      ['A place with each change', 'If the driver allows it, the nearest town is saved with the time.'],
    ],
    steps: ['The driver taps what they are doing.', 'The app adds up the hours.', 'The gauge and limits change.', 'The office sees it on the dispatch board.'],
    note: 'This is a working record. It is not a certified ELD or tachograph, so drivers must still keep the official log their country requires.',
  },
  {
    slug: 'delivery-proof', icon: 'pen', name: 'Delivery proof and waiting time',
    title: 'Prove how long your truck was held',
    summary: 'One button for each step of the trip, a clock while you wait, and a signature at delivery.',
    description: 'Record truck arrival, loading and delivery, measure waiting time against the free time agreed, and collect signed proof of delivery.',
    problem: 'A truck stands at a gate for five hours. You send a bill for the wait, the client disagrees, and all you have is a phone call to remember.',
    points: [
      ['One button at a time', 'Arrived, loaded, left, arrived, delivered. The driver only sees the next one.'],
      ['A clock that is fair', 'It starts on arrival, or at the planned time if the truck is early.'],
      ['Free time for each client', 'Set what you agreed. The clock turns orange when it is used up.'],
      ['The office is told', 'Dispatchers get a notification while there is still time to call the client.'],
      ['Signed on the phone', 'The receiver types their name and signs with a finger.'],
      ['A report to send', 'Times, places, waiting and the signature together, to print or save as a PDF.'],
    ],
    steps: ['The driver presses "Arrived".', 'The clock counts the wait.', 'The receiver signs.', 'You send the report with your invoice.'],
    note: 'Buttons need an internet connection. If a step is missed, the report says so and never guesses.',
  },
  {
    slug: 'compliance', icon: 'shield', name: 'Papers and compliance',
    title: 'Know about an expired paper before the police do',
    summary: 'Registration, insurance, inspection and licence dates, with warnings 30 days before they run out.',
    description: 'Track truck registration, insurance, inspection and driver licence dates, with warnings 30 days before they expire.',
    problem: 'One forgotten insurance date can stop a truck at the roadside, with the client\'s cargo on it.',
    points: [
      ['Three papers for each truck', 'Registration, insurance and inspection dates.'],
      ['Driver licences', 'Licence number, country and expiry date for each driver.'],
      ['Warning lights', 'Green is valid, amber runs out within 30 days, and red has expired.'],
      ['The most urgent first', 'Lists start with whatever runs out soonest.'],
      ['Told twice', 'A notification when a paper is running out, and another when it has expired.'],
      ['Official register check', 'Trucks registered in the Netherlands can be checked with the official RDW register.'],
    ],
    steps: ['Add the dates once.', 'The app watches them every day.', 'The right people are told.', 'Enter the new date and the warning clears.'],
    note: 'More official registers will be added country by country, as each one gives us access.',
  },
  {
    slug: 'fuel', icon: 'fuel', name: 'Fuel tracking',
    title: 'See what each trip really burns',
    summary: 'Drivers add each fill-up on the road. The app works out consumption and keeps the costs.',
    description: 'Track truck fuel fill-ups, costs and real consumption in litres per 100 km or miles per gallon.',
    problem: 'Fuel is one of the biggest costs in trucking, and a pile of receipts does not tell you where it went.',
    points: [
      ['Quick to add', 'Amount, odometer, cost and currency, from the driver\'s phone.'],
      ['Honest figures', 'Consumption is measured between two full tanks, not guessed.'],
      ['Your units', 'Litres or US gallons, kilometres or miles.'],
      ['Any currency', 'Costs in different currencies are never mixed together.'],
      ['Month against month', 'Owners compare the last 30 days with the 30 before.'],
      ['Kept with the trip', 'Every fill-up stays on the trip it belongs to.'],
    ],
    steps: ['The driver fills the tank.', 'They add it to the trip.', 'The next full tank gives the consumption.', 'Owners see the totals.'],
    note: 'No sensor is needed. Fuel sensors are planned as an optional extra for later.',
  },
  {
    slug: 'profit', icon: 'money', name: 'Profit and invoices',
    title: 'Know which trips make money, and which ones lose it',
    summary: 'Prices, expenses, waiting fees and invoices on each trip, with the losses shown first.',
    description: 'See trucking profit for each trip, truck and client. Record tolls, border fees and repairs, charge waiting time and make invoices.',
    problem: 'The trucks were busy all month, but the bank balance did not grow. Without the cost of each trip, nobody can say which one was the problem.',
    points: [
      ['Costs from the road', 'Drivers add tolls, border fees, parking, repairs and allowances as they happen.'],
      ['Profit for each trip', 'The price, minus the fuel and expenses recorded on that trip.'],
      ['Losses first', 'Compare trips, trucks and clients over a month, three months or a year.'],
      ['Charge for waiting', 'Set an hourly fee for each client. The clock works out the amount.'],
      ['Invoices in a minute', 'Numbered, with your own tax rate, ready to print or save as a PDF.'],
      ['For owners only', 'Drivers and dispatchers never see prices, invoices or profit.'],
    ],
    steps: ['The owner sets the price.', 'Costs are added on the road.', 'The trip is delivered and invoiced.', 'You see what is left.'],
    note: 'Currencies are never mixed or converted. Invoices are not sent to a tax authority.',
  },
  {
    slug: 'fleet', icon: 'truck', name: 'Fleet yard',
    title: 'Every truck in its bay, with its status in plain sight',
    summary: 'See which trucks are ready, which are on the road, and which are held back by expired papers.',
    description: 'See every truck in your fleet at a glance: ready, on the road or held back by expired papers.',
    problem: 'When a client calls, you need a truck that is free and legal. Finding one should not take five phone calls.',
    points: [
      ['A bay for each truck', 'Ready, on the road, or papers expired.'],
      ['Trucks from many countries', 'Each truck keeps the country where it is registered.'],
      ['The details that matter', 'Make, model, year, type and how much it can carry.'],
      ['One tap to its trip', 'Open the trip a truck is on, straight from the yard.'],
      ['No double entries', 'The same number cannot be added to your fleet twice.'],
      ['Clients beside it', 'Keep the people you carry for in the same place.'],
    ],
    steps: ['Add each truck once.', 'Add its paper dates.', 'Choose it when planning a trip.', 'The yard shows where it stands.'],
  },
  {
    slug: 'control-room', icon: 'board', name: 'Control room',
    title: 'The whole company on one screen',
    summary: 'Trips on the road, late trips, the next departures and papers to renew, refreshed every minute.',
    description: 'A trucking dispatch dashboard with trips on the road, late trips, next departures and papers to renew.',
    problem: 'Owners and dispatchers lose hours asking "where are we?". The answer should already be on the screen.',
    points: [
      ['Counters', 'On the road, running late, leaving soon, ready trucks and papers to renew.'],
      ['Dispatch board', 'Each trip as a road, with its driver, duty and hours left.'],
      ['Notifications', 'A bell for late trips and papers running out.'],
      ['Next departures', 'Trips leaving in the next 7 days, and any that have not started on time.'],
      ['Figures for owners', 'Completed trips, distance and fuel costs, shown only to owners.'],
      ['A guide for new companies', 'A short checklist takes you to your first trip.'],
    ],
    steps: ['Log in.', 'Look at the counters.', 'Open anything that is late.', 'Get on with your day.'],
  },
];

export const findFeature = (slug) => features.find((feature) => feature.slug === slug);

export const faqs = [
  {
    group: 'Getting started',
    items: [
      ['What is Reliant Carriers?', 'Software for trucking companies. It keeps trips, driving hours, fuel, trucks, papers, drivers and clients together, so the office and the drivers work from the same record. We are not a transport company.'],
      ['Who should sign up?', 'The owner or manager of the company. You then invite dispatchers and drivers with a link, and they join your company from there.'],
      ['Do I need to install anything?', 'No. It opens in the web browser on a phone, tablet or computer. You need an internet connection.'],
      ['Do I need to buy trackers or other devices?', 'No. Everything on this website works without any device. Trackers, dashcams and fuel sensors are planned for later, as optional extras.'],
    ],
  },
  {
    group: 'Free trial',
    items: [
      ['How does the free trial work?', `You can use every feature free for ${TRIAL_DAYS} days, with your whole team.`],
      ['Do I need a bank card?', 'No. We do not ask for card details, so nothing can be charged by surprise.'],
      ['Can I try it without an account?', 'Yes. The live demo gives you a made-up trucking company to use for a day, as its owner, dispatcher or driver.'],
      ['What happens after the trial?', 'Nothing is deleted. Your company can still see every record, but cannot add or change any until you continue. You decide whether you want to continue. Talk to us and we will discuss a plan that fits the size of your fleet.'],
    ],
  },
  {
    group: 'Drivers and rules',
    items: [
      ['Does it replace my ELD or tachograph?', 'No. The duty log is a working record, not a certified ELD or tachograph. Drivers must still keep the official log their country requires.'],
      ['Which driving-hour rules are included?', 'The standard limits for the USA, the European countries that follow EU rules, the UK, and Kenya. In other countries the duty log works, but time left is not shown, because a wrong answer would be worse than none.'],
      ['Can the office see where a driver is?', 'Only the last place the driver recorded, and only if they allowed their phone to share it. There is no live tracking today.'],
      ['Can a driver change old duty records?', 'No. Drivers can add to their log but cannot rewrite it, so the record can be trusted.'],
    ],
  },
  {
    group: 'Countries and data',
    items: [
      ['Where can I use it?', 'Companies can use it worldwide, except where the law does not allow it. The Countries page shows what is included for yours.'],
      ['Can other companies see my data?', 'No. Each company sees only its own trucks, drivers, clients and trips.'],
      ['Who made it?', 'Reliant Carriers is designed and built in Nairobi, Kenya.'],
    ],
  },
];

export const roles = [
  {
    name: 'Owners', icon: 'building', title: 'See the business, not just the trucks',
    text: 'You get the whole picture without calling anyone, and you decide who has access.',
    does: ['See trips, distance and fuel costs', 'Invite people and remove access', 'Know which papers need money soon', 'Do everything a dispatcher can do'],
    day: [
      ['07:30', 'Check the counters. Two trips on the road, none late.'],
      ['10:00', 'The bell shows a truck\'s insurance ends in 30 days. Plan the renewal.'],
      ['13:30', 'A new dispatcher starts today. Send them an invite link.'],
      ['17:00', 'Compare this month\'s fuel cost with the last.'],
    ],
  },
  {
    name: 'Dispatchers', icon: 'board', title: 'Plan the day without the phone calls',
    text: 'You run the trips. The app tells you about clashes and late trucks, and leaves the decision to you.',
    does: ['Create and change trips', 'Keep trucks, clients and licences up to date', 'See each driver\'s duty and hours left', 'Hear about trips that are running late'],
    day: [
      ['06:00', 'See today\'s departures and which trucks are ready.'],
      ['09:15', 'A client calls. Find a free truck, plan the trip, and the driver is told.'],
      ['11:00', 'Check the board. One driver has an hour of driving left.'],
      ['14:40', 'A trip passes its drop-off time. Open it and call the driver.'],
    ],
  },
  {
    name: 'Drivers', icon: 'person', title: 'Less paperwork, more certainty',
    text: 'You see your own trips, your own hours and your own papers. Big buttons, few words.',
    does: ['Open a trip and see where, when and what', 'Record duty with one tap', 'See how long you may still drive', 'Add fuel from the pump'],
    day: [
      ['05:45', 'The bell shows a new trip. Open it and check the cargo.'],
      ['06:30', 'Tap "Driving" and leave the yard.'],
      ['10:20', 'The gauge says a break is close. Stop, tap "Off duty" and rest.'],
      ['15:00', 'Fill the tank and add the fuel to the trip.'],
    ],
  },
];

export const setupSteps = [
  ['Create your company', 'Enter your company name, its country and your own details. No card is needed.'],
  ['Add your trucks', 'Number, make, model and paper dates. The yard fills up as you go.'],
  ['Add your clients', 'The companies you carry goods for, so each trip has a name behind it.'],
  ['Invite your team', 'Create a link for each driver or dispatcher and send it however you like. It works once, for 7 days.'],
  ['Create your first trip', 'Choose the towns, times, truck and driver. The driver gets a notification.'],
  ['Watch it move', 'As the driver records duty and fuel, the control room follows along.'],
];

export const roadmap = [
  ['Working today', 'valid', ['Trips, clients and cargo', 'Delivery proof and waiting time', 'Duty log and hours left', 'Truck papers and licences', 'Fuel and consumption', 'Expenses, profit and invoices', 'Dashboards and notifications', 'An agent that suggests, while people decide']],
  ['Next', 'new', ['Rules for more countries', 'More official truck registers', 'Email notifications']],
  ['Later', 'new', ['Optional truck trackers', 'Dashcams and fuel sensors', 'AI that writes and answers questions, while people decide']],
];
