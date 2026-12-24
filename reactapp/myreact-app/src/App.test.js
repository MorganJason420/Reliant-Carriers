import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import axios from 'axios';
import App from './App';

// Pretend server and map, so these tests need no backend or internet
jest.mock('axios', () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn() } }));
jest.mock('react-leaflet', () => {
  const { createElement } = require('react');
  return {
    MapContainer: ({ children }) => createElement('div', null, children),
    TileLayer: () => null, Marker: () => null, Popup: () => null, Polyline: () => null,
    CircleMarker: ({ center, children }) => createElement('div', null, children, ` at ${center.lat}, ${center.lng}`),
    Tooltip: ({ children }) => children,
  };
});

const DRIVER_HOME = '/UserHomePage';
const ADMIN_HOME = '/AdminHomePage';

function openAs(role, path) {
  if (role) {
    localStorage.setItem('token', 'test-token');
    localStorage.setItem('user', JSON.stringify({ username: 'asha', role, token: 'test-token' }));
  }
  window.history.pushState({}, '', path);
  render(<App />);
}

const expectPath = (path) => waitFor(() => expect(window.location.pathname).toBe(path));
const clickLink = (name) => fireEvent.click(screen.getByRole('link', { name }));
const clickButton = (name) => fireEvent.click(screen.getByRole('button', { name }));

beforeEach(() => {
  localStorage.clear();
  window.scrollTo = jest.fn();
  Element.prototype.scrollIntoView = jest.fn();
  axios.get.mockImplementation((url) => Promise.resolve({ data: url.includes('/trips/') ? [] : { username: 'asha' } }));
});

describe('everyone lands on the right page', () => {
  test.each([
    // who, opens, ends up on
    [null, '/', '/'],
    [null, '/login', '/login'],
    [null, '/signup', '/signup'],
    [null, DRIVER_HOME, '/login'],
    [null, ADMIN_HOME, '/login'],
    [null, '/unknown', '/'],
    ['user', '/', DRIVER_HOME],
    ['user', '/login', DRIVER_HOME],
    ['user', '/signup', DRIVER_HOME],
    ['user', DRIVER_HOME, DRIVER_HOME],
    ['user', ADMIN_HOME, DRIVER_HOME],
    ['user', '/unknown', DRIVER_HOME],
    ['admin', '/', ADMIN_HOME],
    ['admin', '/login', ADMIN_HOME],
    ['admin', '/signup', ADMIN_HOME],
    ['admin', DRIVER_HOME, ADMIN_HOME],
    ['admin', ADMIN_HOME, ADMIN_HOME],
    ['admin', '/unknown', ADMIN_HOME],
    [null, '/profile', '/login'],
    ['user', '/profile', '/profile'],
    ['admin', '/profile', ADMIN_HOME],
    [null, '/trips', '/login'],
    ['user', '/trips', '/trips'],
    ['admin', '/trips', ADMIN_HOME],
    [null, '/trips/3', '/login'],
    ['admin', '/trips/3', ADMIN_HOME],
  ])('%s opening %s goes to %s', async (role, path, expected) => {
    openAs(role, path);
    await expectPath(expected);
    // Wait for the page's profile request, so nothing is left running
    if (role) await waitFor(() => expect(axios.get).toHaveBeenCalled());
    expect(window.location.pathname).toBe(expected);
  });
});

describe('logging in and out', () => {
  test.each([[true, ADMIN_HOME], [false, DRIVER_HOME]])('login with is_staff=%s goes to %s', async (is_staff, home) => {
    axios.post.mockResolvedValue({ data: { token: 'new-token', username: 'asha', is_staff } });
    openAs(null, '/login');
    fireEvent.change(screen.getByPlaceholderText('Enter username'), { target: { value: 'asha' } });
    fireEvent.change(screen.getByPlaceholderText('Enter password'), { target: { value: 'secret' } });
    clickButton('Login');
    await expectPath(home);
    expect(localStorage.getItem('token')).toBe('new-token');
  });

  test('a failed login shows the reason', async () => {
    jest.spyOn(console, 'error').mockImplementation(() => {});
    axios.post.mockRejectedValue({ response: { data: { non_field_errors: ['Invalid username or password.'] } } });
    openAs(null, '/login');
    clickButton('Login');
    expect(await screen.findByText('Invalid username or password.')).toBeInTheDocument();
    expect(localStorage.getItem('token')).toBeNull();
  });

  test.each([['user', DRIVER_HOME], ['admin', ADMIN_HOME]])('%s can log out', async (role, home) => {
    openAs(role, home);
    clickButton('Logout');
    await expectPath('/login');
    expect(localStorage.getItem('user')).toBeNull();
    expect(localStorage.getItem('token')).toBeNull();
  });

  test.each([['user', DRIVER_HOME], ['admin', ADMIN_HOME]])('%s with a rejected token must log in again', async (role, home) => {
    jest.spyOn(console, 'error').mockImplementation(() => {});
    axios.get.mockRejectedValue({ response: { status: 401 } });
    openAs(role, home);
    await expectPath('/login');
    expect(localStorage.getItem('token')).toBeNull();
  });

  test('a server problem does not log people out', async () => {
    const logged = jest.spyOn(console, 'error').mockImplementation(() => {});
    axios.get.mockRejectedValue(new Error('Network Error'));
    openAs('user', DRIVER_HOME);
    await waitFor(() => expect(logged).toHaveBeenCalled());
    expect(window.location.pathname).toBe(DRIVER_HOME);
    expect(localStorage.getItem('token')).toBe('test-token');
  });
});

describe('sidebar', () => {
  const setScreenWidth = (width) => { window.innerWidth = width; };
  const menuButton = (name) => screen.queryByRole('button', { name });

  afterEach(() => setScreenWidth(1024));

  test.each([['user', DRIVER_HOME, 'DRIVER PORTAL'], ['admin', ADMIN_HOME, 'ADMIN PORTAL']])(
    '%s has a menu with working links on every page', async (role, home, badge) => {
      openAs(role, home);
      expect(screen.getByText(badge)).toBeInTheDocument();
      clickLink('About');
      await expectPath('/about');
      expect(screen.getByText(badge)).toBeInTheDocument();
      clickLink('Contact Us');
      await expectPath('/contact');
      clickLink('Home');
      await expectPath(home);
    });

  test('visitors have no sidebar', () => {
    openAs(null, '/');
    expect(menuButton('Close menu')).toBeNull();
    expect(menuButton('Open menu')).toBeNull();
  });

  test('drivers do not see the admin items', () => {
    openAs('user', '/about');
    expect(screen.queryByText('Fleet Management')).toBeNull();
  });

  test('can be closed and opened again', () => {
    openAs('user', '/about');
    clickButton('Close menu');
    expect(menuButton('Close menu')).toBeNull();
    clickButton('Open menu');
    expect(menuButton('Close menu')).toBeInTheDocument();
  });

  test('on phones it starts closed, and closes after choosing a link', async () => {
    setScreenWidth(400);
    openAs('user', '/about');
    clickButton('Open menu');
    clickLink('Contact Us');
    await expectPath('/contact');
    expect(menuButton('Open menu')).toBeInTheDocument();
  });

  test('logging out from any page goes to login', async () => {
    openAs('user', '/about');
    clickButton('Logout');
    await expectPath('/login');
    expect(localStorage.getItem('token')).toBeNull();
  });
});

describe('driver profile', () => {
  const profile = {
    username: 'asha', firstname: 'Asha', lastname: 'Test', email: 'asha@example.com',
    phone: null, city: null, state: null, role: 'user',
  };
  beforeEach(() => axios.get.mockResolvedValue({ data: profile }));

  test('opens from the menu and shows the saved details', async () => {
    openAs('user', DRIVER_HOME);
    clickLink('Profile');
    await expectPath('/profile');
    expect(await screen.findByLabelText('First name')).toHaveValue('Asha');
    expect(screen.getByLabelText('City')).toHaveValue('');
  });

  test('saves changes using the login token', async () => {
    axios.put.mockImplementation((url, details) => Promise.resolve({ data: { ...profile, ...details } }));
    openAs('user', '/profile');
    fireEvent.change(await screen.findByLabelText('City'), { target: { value: 'Mombasa' } });
    clickButton('Save changes');
    expect(await screen.findByText('Your profile has been saved.')).toBeInTheDocument();
    const [url, details, options] = axios.put.mock.calls[0];
    expect(url).toBe('http://localhost:8000/api/profile/');
    expect(details).toEqual({
      firstname: 'Asha', lastname: 'Test', email: 'asha@example.com', phone: '', city: 'Mombasa', state: '',
    });
    expect(options.headers.Authorization).toBe('Token test-token');
  });

  test('shows the reason next to a field Django rejects, and keeps what was typed', async () => {
    axios.put.mockRejectedValue({ response: { status: 400, data: { phone: ['Too long.'] } } });
    openAs('user', '/profile');
    fireEvent.change(await screen.findByLabelText('Phone'), { target: { value: '123' } });
    clickButton('Save changes');
    expect(await screen.findByText('Too long.')).toBeInTheDocument();
    expect(screen.getByLabelText('Phone')).toHaveValue('123');
  });

  test('says so when the profile cannot be loaded', async () => {
    axios.get.mockRejectedValue(new Error('Network Error'));
    openAs('user', '/profile');
    expect(await screen.findByText(/could not load your profile/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save changes' })).toBeNull();
  });

  test('a rejected token while saving goes to login', async () => {
    axios.put.mockRejectedValue({ response: { status: 401 } });
    openAs('user', '/profile');
    await screen.findByLabelText('City');
    clickButton('Save changes');
    await expectPath('/login');
  });
});

// A trip page asks for the trip and its duty log separately. The trip list is empty here.
const noLog = {
  now: '2026-02-05T15:00:00Z', can_change: false, my_status: null, country: 'Kenya', hours: null,
  people: [{ id: 1, name: 'Asha Test', is_me: true, changes: [] }],
};
const giveTrip = (trip, log = noLog) =>
  axios.get.mockImplementation((url) => {
    if (url.endsWith('/trips/')) return Promise.resolve({ data: [] });
    return Promise.resolve({ data: url.endsWith('/duty/') ? log : trip });
  });

describe('my trips', () => {
  const listed = {
    id: 3, status: 'in_progress', vehicle: 'KDA 123A',
    pickup_time: '2026-02-05T06:00:00Z', drop_off_time: '2026-02-05T14:00:00Z',
    pickup_location: { lat: -1.1, lng: 37.02, place: 'Juja' },
    drop_off_location: { lat: -0.57, lng: 37.5, place: 'Embu' },
  };
  const unnamed = {
    ...listed, id: 2, status: '', vehicle: null, drop_off_location: { lat: 0, lng: 0, place: null },
  };
  const person = {
    name: 'Asha Test', phone: '0700', licence_number: 'DL-1', licence_country: 'Kenya',
    licence_expiry: { date: '2027-06-01', status: 'valid' },
  };
  const full = {
    ...listed,
    current_location: { lat: -0.8, lng: 37.2, place: null },
    estimated_distance_miles: 1200, estimated_duration_hours: null, fuel_stops_required: 0,
    vehicle: {
      registration_number: 'KDA 123A', registration_country: 'Kenya', make: 'Scania', model: 'R450', year: 2020,
      vehicle_type: 'Tractor unit', capacity_kg: 28000, registration_expiry: { date: '2026-01-10', status: 'expired' },
      insurance_expiry: { date: '2026-02-20', status: 'expires_soon' }, inspection_expiry: null,
    },
    driver: person,
    co_driver: { ...person, name: 'Brian Mate' },
    client: { company_name: 'Tea Exports', contact_person: '', phone: '0711', email: 'tea@example.com' },
    cargo: [{ id: 1, description: 'Tea chests', quantity: 40, weight_kg: 2000, notes: 'Keep dry' }],
  };
  // The value shown under a label in one section, e.g. fact('TRUCK', 'Insurance')
  const fact = (section, label) =>
    within(within(screen.getByRole('heading', { name: section }).closest('section')).getByText(label).closest('div'))
      .getByRole('definition').textContent;

  test.each(['View my trips', 'My Trips'])('"%s" on the home page opens it', async (link) => {
    openAs('user', DRIVER_HOME);
    clickLink(link);
    await expectPath('/trips');
    expect(await screen.findByText(/You have no trips yet/)).toBeInTheDocument();
  });

  test('lists trips by place name, and clicking one asks for its details', async () => {
    axios.get.mockResolvedValue({ data: [listed, unnamed] });
    openAs('user', '/trips');
    const card = await screen.findByRole('link', { name: /Juja to Embu/ });
    expect(card).toHaveTextContent('In progress');
    expect(card).toHaveTextContent('Truck: KDA 123A');
    expect(screen.getByRole('link', { name: /Trip 2/ })).toHaveTextContent('Status not set');

    giveTrip(full);
    fireEvent.click(card);
    await expectPath('/trips/3');
    expect(await screen.findByRole('heading', { name: 'Juja to Embu' })).toBeInTheDocument();
    expect(axios.get).toHaveBeenCalledWith('http://localhost:8000/api/trips/3/', expect.anything());
    clickLink('Back to my trips');
    await expectPath('/trips');
  });

  test('details show the journey, truck, people, client, cargo and map', async () => {
    giveTrip(full);
    openAs('user', '/trips/3');
    await screen.findByRole('heading', { name: 'Juja to Embu' });
    expect(fact('JOURNEY', 'From')).toBe('Juja');
    expect(fact('JOURNEY', 'To')).toBe('Embu');
    expect(fact('JOURNEY', 'Current location')).toBe('Not set');
    expect(fact('JOURNEY', 'Distance')).toBe('1,200 miles');
    expect(fact('JOURNEY', 'Estimated time')).toBe('Not set');
    expect(fact('JOURNEY', 'Fuel stops')).toBe('0'); // no stops needed, not "Not set"
    expect(fact('TRUCK', 'Registration number')).toBe('KDA 123A');
    expect(fact('TRUCK', 'Registration')).toBe('Expired Jan 10, 2026');
    expect(fact('TRUCK', 'Insurance')).toBe('Expires soon Feb 20, 2026');
    expect(fact('TRUCK', 'Inspection')).toBe('Not set');
    expect(fact('DRIVER', 'Name')).toBe('Asha Test');
    expect(fact('DRIVER', 'Licence')).toBe('Valid Jun 1, 2027');
    expect(fact('CO-DRIVER', 'Name')).toBe('Brian Mate');
    expect(fact('CLIENT', 'Company')).toBe('Tea Exports');
    expect(fact('CLIENT', 'Contact person')).toBe('Not set');
    expect(screen.getByText('40 x Tea chests')).toBeInTheDocument();
    expect(screen.getByText('Weight: 2,000 kg')).toBeInTheDocument();
    expect(screen.getByText('Keep dry')).toBeInTheDocument();
    expect(screen.getByText('Pickup at -1.1, 37.02')).toBeInTheDocument();
    expect(screen.getByText('Current location at -0.8, 37.2')).toBeInTheDocument();
  });

  test('details of a trip with nothing filled in say so', async () => {
    giveTrip({ ...full, vehicle: null, co_driver: null, client: null, cargo: [] });
    openAs('user', '/trips/3');
    expect(await screen.findByText(/No truck has been set/)).toBeInTheDocument();
    expect(screen.getByText(/no co-driver/)).toBeInTheDocument();
    expect(screen.getByText(/No client/)).toBeInTheDocument();
    expect(screen.getByText(/No cargo/)).toBeInTheDocument();
  });

  test.each([
    ['/trips', { response: { status: 500 } }, /could not load your trips/],
    ['/trips/3', { response: { status: 500 } }, /could not load this trip/],
    ['/trips/3', { response: { status: 404 } }, /could not find this trip/],
  ])('%s explains a problem', async (path, error, message) => {
    axios.get.mockRejectedValue(error);
    openAs('user', path);
    expect(await screen.findByText(message)).toBeInTheDocument();
  });

  test.each(['/trips', '/trips/3'])('%s sends a rejected token to login', async (path) => {
    axios.get.mockRejectedValue({ response: { status: 401 } });
    openAs('user', path);
    await expectPath('/login');
  });
});

describe('duty log', () => {
  const point = { lat: 0, lng: 0, place: null };
  const trip = {
    id: 3, status: 'in_progress', pickup_time: '2026-02-05T06:00:00Z', drop_off_time: '2026-02-05T14:00:00Z',
    pickup_location: point, drop_off_location: point, current_location: point,
    vehicle: null, driver: { name: 'Asha Test' }, co_driver: null, client: null, cargo: [],
  };
  // Times without a Z are local, so these tests mean the same in every time zone
  const at = (time) => new Date(`2026-02-${time}`).toISOString();
  const log = {
    now: at('05T15:00'), can_change: true, my_status: 'driving', country: 'United States',
    hours: {
      rules: 'USA', driving_left_minutes: 135,
      limits: [{ label: 'Driving this shift', limit_minutes: 660, left_minutes: 135 }],
    },
    people: [
      {
        id: 1, name: 'Asha Test', is_me: true, changes: [
          { id: 10, status: 'on_duty', started_at: at('04T22:00'), ended_at: at('05T06:00'), place: 'Juja' },
          { id: 11, status: 'driving', started_at: at('05T06:00'), ended_at: null, place: '' },
        ],
      },
      { id: 2, name: 'Brian Mate', is_me: false, changes: [] },
    ],
  };
  const openLog = async (changes = {}) => {
    giveTrip(trip, { ...log, ...changes });
    openAs('user', '/trips/3');
    await screen.findByText(/working record/);
    await waitFor(() => expect(screen.queryByText('Loading the log...')).toBeNull());
  };
  const useLocation = (geolocation) =>
    Object.defineProperty(navigator, 'geolocation', { value: geolocation, configurable: true });

  afterEach(() => useLocation(undefined));

  test('shows the hours left and today, splitting a duty that crosses midnight', async () => {
    await openLog();
    expect(screen.getByText('2h 15m')).toBeInTheDocument();
    expect(screen.getByText('2h 15m left of 11h 0m')).toBeInTheDocument();
    expect(screen.getByText(/On duty, not driving, near Juja \(6h 0m\)/)).toBeInTheDocument();
    expect(screen.getByText(/Driving \(9h 0m so far\)/)).toBeInTheDocument();
    expect(screen.getByTitle('Driving: 9h 0m')).toHaveStyle({ left: '25%', width: '37.5%' });
    expect(screen.getByText('Nothing recorded on this day.')).toBeInTheDocument(); // the co-driver
    expect(screen.getByRole('button', { name: 'Next day' })).toBeDisabled();

    clickButton('Previous day');
    expect(screen.getByText(/On duty, not driving, near Juja \(2h 0m\)/)).toBeInTheDocument();
    expect(screen.queryByText(/so far/)).toBeNull();
    expect(screen.getByRole('button', { name: 'Previous day' })).toBeDisabled();
  });

  test('saves a new status with the location', async () => {
    useLocation({ getCurrentPosition: (found) => found({ coords: { latitude: -1.2, longitude: 36.8 } }) });
    axios.post.mockResolvedValue({ data: { ...log, my_status: 'off_duty' } });
    await openLog();
    expect(screen.getByRole('button', { name: 'Driving' })).toBeDisabled();
    clickButton('Off duty');
    expect(await screen.findByText('Your status has been saved.')).toBeInTheDocument();
    expect(axios.post).toHaveBeenLastCalledWith(
      'http://localhost:8000/api/trips/3/duty/', { status: 'off_duty', lat: -1.2, lng: 36.8 },
      { headers: { Authorization: 'Token test-token' } },
    );
    expect(screen.getByRole('button', { name: 'Off duty' })).toHaveAttribute('aria-pressed', 'true');
  });

  test('still saves when the driver does not share their location', async () => {
    useLocation({ getCurrentPosition: (found, refused) => refused() });
    axios.post.mockResolvedValue({ data: log });
    await openLog();
    clickButton('Sleeper berth');
    await screen.findByText('Your status has been saved.');
    expect(axios.post).toHaveBeenLastCalledWith(expect.any(String), { status: 'sleeper' }, expect.anything());
  });

  test('explains a change Django refuses, and can be tried again', async () => {
    axios.post.mockRejectedValue({ response: { status: 400, data: { detail: 'This trip is closed.' } } });
    await openLog();
    clickButton('Off duty');
    expect(await screen.findByText('This trip is closed.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Off duty' })).toBeEnabled();
  });

  test('says clearly when there is no driving time left', async () => {
    await openLog({ hours: { ...log.hours, driving_left_minutes: 0 } });
    expect(screen.getByText('No driving time left')).toBeInTheDocument();
  });

  test.each([['Kenya', /not worked out for trucks registered in Kenya/], [null, /once this trip has a truck/]])(
    'no hours left for %s', async (country, message) => {
      await openLog({ hours: null, country });
      expect(screen.getByText(message)).toBeInTheDocument();
    });

  test('a closed trip shows its log without buttons', async () => {
    await openLog({ can_change: false, hours: null });
    expect(screen.queryByRole('button', { name: 'Off duty' })).toBeNull();
    expect(screen.getByText('Asha Test (you)')).toBeInTheDocument();
  });

  test('a long rest after the trip does not add empty days', async () => {
    const [first] = log.people;
    const changes = [...first.changes.slice(0, 1), { ...first.changes[1], status: 'off_duty' }];
    await openLog({ now: at('25T15:00'), people: [{ ...first, changes }] });
    expect(screen.getByText('Feb 5, 2026')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Next day' })).toBeDisabled();
  });
});

describe('public pages', () => {
  test.each([[null], ['user'], ['admin']])('%s can open About', async (role) => {
    openAs(role, '/about');
    expect(await screen.findByText('WHO WE ARE')).toBeInTheDocument();
  });

  test.each([[null], ['user'], ['admin']])('%s can open Contact', async (role) => {
    openAs(role, '/contact');
    expect(await screen.findByRole('heading', { name: 'CONTACT' })).toBeInTheDocument();
  });

  test('menu links work', async () => {
    openAs(null, '/');
    clickLink('About');
    await expectPath('/about');
    clickLink('Contact Us');
    await expectPath('/contact');
    clickLink('Services');
    await expectPath('/');
    await waitFor(() => expect(Element.prototype.scrollIntoView).toHaveBeenCalled());
  });

  test('landing page buttons work', async () => {
    openAs(null, '/');
    clickButton('Discover More');
    await expectPath('/about');
    clickLink('Home');
    await expectPath('/');
    clickButton('Get Started');
    await expectPath('/signup');
  });
});
