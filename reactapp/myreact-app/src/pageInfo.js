// The browser tab title and the text search engines show, for each public page.
// Keep titles under about 60 letters and descriptions under about 155, or Google cuts them.
// The home page's are also in public/index.html, for visitors that don't run JavaScript.
const pages = {
  '/': {
    title: 'Trucking Management Software | Reliant Carriers',
    description: 'Trucking management software for trips, driver duty logs, fuel, trucks and expiring papers. For trucking companies in Africa, Europe and the USA.',
  },
  '/about': {
    title: 'About Our Trucking Software | Reliant Carriers',
    description: 'Reliant Carriers is trucking management software that keeps the office and its drivers working from the same trip records.',
  },
  '/contact': {
    title: 'Contact Us | Reliant Carriers',
    description: 'Ask about Reliant Carriers trucking management software. Send us a message, call or email our office in Nairobi, Kenya.',
  },
  '/login': { title: 'Log In | Reliant Carriers' },
  '/signup': { title: 'Create a Company Account | Reliant Carriers' },
};

export function showPageInfo(path) {
  const { title = 'Reliant Carriers', description = pages['/'].description } = pages[path] || {};
  document.title = title;
  document.querySelector('meta[name="description"]')?.setAttribute('content', description);
}
