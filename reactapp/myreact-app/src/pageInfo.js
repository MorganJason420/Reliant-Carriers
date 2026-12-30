import { features, TRIAL_DAYS } from './siteContent';

// The browser tab title and the text search engines show, for each public page.
// Keep titles under about 60 letters and descriptions under about 155, or Google cuts them.
// The home page's are also in public/index.html, for visitors that don't run JavaScript.
const pages = {
  ...Object.fromEntries(features.map(({ slug, name, description }) => [
    `/features/${slug}`, { title: `${name} for Trucking Companies | Reliant Carriers`, description },
  ])),
  '/': {
    title: 'Trucking Management Software | Reliant Carriers',
    description: 'Trucking management software for trips, driver duty logs, fuel, trucks and expiring papers. For trucking companies in Africa, Europe and the USA.',
  },
  '/about': {
    title: 'About Our Trucking Software | Reliant Carriers',
    description: 'Built in Nairobi, Kenya. Reliant Carriers is trucking management software that keeps the office and its drivers working from the same trip records.',
  },
  '/contact': {
    title: 'Contact Us | Reliant Carriers',
    description: 'Ask about Reliant Carriers trucking management software. Send us a message, call or email our office in Nairobi, Kenya.',
  },
  '/features': {
    title: 'Trucking Software Features | Reliant Carriers',
    description: 'Trip management, driving hours, papers, fuel, fleet yard and a control room: see each feature with examples.',
  },
  '/how-it-works': {
    title: 'How Our Trucking Software Works | Reliant Carriers',
    description: 'Create your company, add trucks, invite drivers and send your first trip. No training or devices needed.',
  },
  '/who-its-for': {
    title: 'For Owners, Dispatchers and Drivers | Reliant Carriers',
    description: 'What truck owners, dispatchers and drivers each see and do in Reliant Carriers, with an example day for each.',
  },
  '/countries': {
    title: 'Countries We Support | Reliant Carriers',
    description: 'Use our trucking software worldwide. Check driving-hour rules, units and register checks for your country.',
  },
  '/free-trial': {
    title: `${TRIAL_DAYS}-Day Free Trial | Reliant Carriers`,
    description: `Try every trucking management feature free for ${TRIAL_DAYS} days. No bank card and no trackers or devices to buy.`,
  },
  '/demo': {
    title: 'Live Demo, No Account Needed | Reliant Carriers',
    description: 'Try our trucking management software now, without an account. Explore a sample company as an owner, dispatcher or driver.',
  },
  '/security': {
    title: 'Security and Privacy | Reliant Carriers',
    description: 'How Reliant Carriers keeps each trucking company\'s trips, drivers and trucks separate and protected.',
  },
  '/faq': {
    title: 'Questions and Answers | Reliant Carriers',
    description: 'Answers about the free trial, driving hours, ELDs and tachographs, countries, devices and your data.',
  },
  '/request': { title: 'Ask for a Truck | Reliant Carriers' },
  '/follow': { title: 'Follow a Delivery | Reliant Carriers' },
  '/statement': { title: 'Your Statement | Reliant Carriers' },
  '/bill': { title: 'Your Invoice | Reliant Carriers' },
  '/login': { title: 'Log In | Reliant Carriers' },
  '/signup': { title: 'Create a Company Account | Reliant Carriers' },
};

export function showPageInfo(path) {
  const { title = 'Reliant Carriers', description = pages['/'].description } = pages[path] || {};
  document.title = title;
  document.querySelector('meta[name="description"]')?.setAttribute('content', description);
}
