import { fireEvent, render, screen, waitFor } from '@testing-library/react';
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
  axios.get.mockResolvedValue({ data: { username: 'asha', trips: [] } });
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
    phone: null, city: null, state: null, trips: [], role: 'user',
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

describe('my trips', () => {
  const older = {
    id: 1, pickup_time: '2026-01-05T06:00:00Z', drop_off_time: '2026-01-05T14:00:00Z',
    current_location: { lat: -1.5, lng: 37 }, pickup_location: { lat: -1.29, lng: 36.82 },
    drop_off_location: { lat: -4.04, lng: 39.66 },
    estimated_distance_miles: 300, estimated_duration_hours: 8, fuel_stops_required: 0,
  };
  const newer = {
    ...older, id: 2, pickup_time: '2026-02-05T06:00:00Z', drop_off_location: { lat: 0.35, lng: 32.58 },
    estimated_distance_miles: 410, estimated_duration_hours: null, fuel_stops_required: null,
  };
  const giveTrips = (trips) => axios.get.mockResolvedValue({ data: { username: 'asha', trips } });

  test.each(['View my trips', 'My Trips'])('"%s" on the home page opens it', async (link) => {
    openAs('user', DRIVER_HOME);
    clickLink(link);
    await expectPath('/trips');
    expect(await screen.findByText(/You have no trips yet/)).toBeInTheDocument();
  });

  test('shows the newest trip first, then the one that is chosen', async () => {
    giveTrips([older, newer]);
    openAs('user', '/trips');
    const cards = await screen.findAllByRole('button', { name: /^Trip/ });
    expect(cards.map((card) => card.querySelector('strong').textContent)).toEqual(['Trip 2', 'Trip 1']);
    expect(screen.getByText('410 miles')).toBeInTheDocument();
    expect(screen.getAllByText('Not set')).toHaveLength(2);
    expect(screen.getByText('Drop-off at 0.35, 32.58')).toBeInTheDocument();

    fireEvent.click(cards[1]);
    expect(cards[1]).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('300 miles')).toBeInTheDocument();
    expect(screen.getByText('0')).toBeInTheDocument(); // no fuel stops, not "Not set"
    expect(screen.getByText('Pickup at -1.29, 36.82')).toBeInTheDocument();
    expect(screen.getByText('Drop-off at -4.04, 39.66')).toBeInTheDocument();
    expect(screen.getByText('Current location at -1.5, 37')).toBeInTheDocument();
  });

  test('says so when the trips cannot be loaded', async () => {
    axios.get.mockRejectedValue(new Error('Network Error'));
    openAs('user', '/trips');
    expect(await screen.findByText(/could not load your trips/)).toBeInTheDocument();
  });

  test('a rejected token goes to login', async () => {
    axios.get.mockRejectedValue({ response: { status: 401 } });
    openAs('user', '/trips');
    await expectPath('/login');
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
