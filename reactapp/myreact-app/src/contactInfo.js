// Shown on both the Contact page and the footer, so change it once here.
export const contactInfo = {
  phone: '+254 116026060',
  email: 'info@reliantcarriers.com',
  location: 'Nairobi, Kenya',
};

// Phone links can't contain spaces
export const phoneLink = `tel:${contactInfo.phone.replace(/\s/g, '')}`;
export const emailLink = `mailto:${contactInfo.email}`;
