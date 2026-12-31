import { minutesLeft } from './restPlan';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import axios from 'axios';
import { shrinkPhoto } from './photo';
import { roundUp, workOut } from './estimate';
import App from './App';
import { features } from './siteContent';

// Pretend server and map, so these tests need no backend or internet
jest.mock('./photo');
jest.mock('axios', () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), patch: jest.fn(), delete: jest.fn() } }));
jest.mock('./components/mapPictures', () => ({ signs: { fuel: {}, truck: {} }, drawSign: () => ({}) }));
// A map that draws nothing, but remembers what it was given
const mockMaps = [];
jest.mock('maplibre-gl', () => {
  class Map {
    constructor(options) {
      Object.assign(this, { options, handlers: {}, sources: {}, layers: [], calls: [] });
      ['addControl', 'setProjection', 'addImage', 'fitBounds', 'flyTo', 'easeTo', 'setTerrain', 'setLayoutProperty', 'remove'].forEach((name) => {
        this[name] = (...given) => { this.calls.push([name, ...given]); };
      });
      mockMaps.push(this);
      setTimeout(() => this.handlers['style.load']?.(), 0);
    }
    on(event, layer, run) { this.handlers[run ? `${event} ${layer}` : event] = run || layer; }
    setStyle(style) { this.style = style; this.sources = {}; this.handlers['style.load'](); }
    getStyle() { return { layers: [] }; }
    hasImage() { return false; }
    addSource(name, source) { this.sources[name] = { ...source, setData(data) { this.data = data; } }; }
    getSource(name) { return this.sources[name]; }
    addLayer(layer) { this.layers.push(layer.id); }
    getCanvas() { return { style: {} }; }
    getBearing() { return 0; }
    getZoom() { return this.zoom || 5; }
    getBounds() { return { getWest: () => 36, getEast: () => 37, getSouth: () => -2, getNorth: () => -1 }; }
  }
  const Control = class {};
  return { __esModule: true, default: { Map, NavigationControl: Control, FullscreenControl: Control, ScaleControl: Control } };
});
const theMap = () => mockMaps[mockMaps.length - 1];
const onMap = (source) => theMap()?.sources[source]?.data.features || [];

const DRIVER_HOME = '/UserHomePage';
const ADMIN_HOME = '/AdminHomePage';

const quietDay = {
  on_road: [], starting_soon: [], papers: [], yard: [], business: null,
  counts: { on_road: 0, starting_soon: 0, papers: 0, late: 0, ready: 0, trucks: 0 },
  setup: { truck: false, driver: true, client: false, trip: false },
};
const noNotifications = { unread: 0, total: 0, items: [] };
const quietCab = {
  now: '2026-02-05T12:00:00Z', has_profile: true, trip: null, upcoming: [], duty: null, hours: null, country: null,
  recent_duty: [], lights: [{ label: 'Your licence', expiry: null }],
};

function openAs(role, path) {
  if (role) {
    localStorage.setItem('token', 'test-token');
    localStorage.setItem('user', JSON.stringify({ username: 'asha', role, company: 'Asha Haulage', token: 'test-token' }));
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
  axios.get.mockImplementation((url) => Promise.resolve({
    data: url.endsWith('/notifications/') ? noNotifications : url.endsWith('/overview/') ? quietDay : url.endsWith('/cab/') ? quietCab : /trips|countries/.test(url) ? [] : { username: 'asha' },
  }));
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
    ['driver', '/', DRIVER_HOME],
    ['driver', '/login', DRIVER_HOME],
    ['driver', '/signup', DRIVER_HOME],
    ['driver', DRIVER_HOME, DRIVER_HOME],
    ['driver', ADMIN_HOME, DRIVER_HOME],
    ['driver', '/unknown', DRIVER_HOME],
    ['owner', '/', ADMIN_HOME],
    ['owner', '/login', ADMIN_HOME],
    ['owner', '/signup', ADMIN_HOME],
    ['owner', DRIVER_HOME, ADMIN_HOME],
    ['owner', ADMIN_HOME, ADMIN_HOME],
    ['owner', '/unknown', ADMIN_HOME],
    [null, '/profile', '/login'],
    [null, '/password', '/login'],
    [null, '/email', '/login'],
    ['driver', '/email', '/email'],
    [null, '/notifications', '/login'],
    ['driver', '/notifications', '/notifications'],
    ['dispatcher', '/notifications', '/notifications'],
    [null, '/demo', '/demo'],
    ['driver', '/demo', DRIVER_HOME],
    [null, '/confirm-email', '/confirm-email'],
    ['owner', '/confirm-email', '/confirm-email'],
    ['driver', '/password', '/password'],
    ['owner', '/password', '/password'],
    [null, '/forgot-password', '/forgot-password'],
    ['driver', '/forgot-password', DRIVER_HOME],
    [null, '/reset-password', '/reset-password'],
    ['driver', '/profile', '/profile'],
    ['owner', '/profile', ADMIN_HOME],
    [null, '/trips', '/login'],
    ['driver', '/trips', '/trips'],
    ['owner', '/trips', '/trips'],
    ...['/request', '/follow', '/bill', '/statement'].flatMap((page) => [null, 'owner', 'driver'].map((role) => [role, page, page])),
    ...['/agent', '/requests', '/returns', '/slots', '/sites', '/regular', '/regular/new', '/borders', '/fleet', '/warehouses', '/maintenance/5', '/clients', '/drivers', '/trips/new', '/trips/3/edit'].flatMap((page) => [
      ['owner', page, page], ['dispatcher', page, page], ['driver', page, DRIVER_HOME], [null, page, '/login'],
    ]),
    [null, '/trips/3', '/login'],
    ['owner', '/trips/3/report', '/trips/3/report'],
    ['dispatcher', '/trips/3/report', '/trips/3/report'],
    ['driver', '/trips/3/report', DRIVER_HOME],
    [null, '/trips/3/report', '/login'],
    ['owner', '/trips/3', '/trips/3'],
    ['dispatcher', '/', ADMIN_HOME],
    ['dispatcher', DRIVER_HOME, ADMIN_HOME],
    ['dispatcher', '/team', ADMIN_HOME],
    ['driver', '/team', DRIVER_HOME],
    ...['/money', '/invoices', '/invoices/4', '/statements', '/statements/7/2026-01'].flatMap((page) => [
      ['owner', page, page], ['dispatcher', page, ADMIN_HOME], ['driver', page, DRIVER_HOME], [null, page, '/login'],
    ]),
    [null, '/team', '/login'],
    ...['owner', 'dispatcher', 'driver'].flatMap((role) => [[role, '/maintenance', '/maintenance'], [role, '/documents', '/documents']]),
    [null, '/maintenance', '/login'],
    [null, '/documents', '/login'],
  ])('%s opening %s goes to %s', async (role, path, expected) => {
    axios.get.mockReturnValue(new Promise(() => {})); // only the address matters here, so pages stay loading
    axios.post.mockReturnValue(new Promise(() => {}));
    openAs(role, path);
    await expectPath(expected);
    expect(window.location.pathname).toBe(expected);
  });
});

describe('logging in and out', () => {
  test.each([['owner', ADMIN_HOME], ['dispatcher', ADMIN_HOME], ['driver', DRIVER_HOME]])('login as %s goes to %s', async (role, home) => {
    axios.post.mockResolvedValue({ data: { token: 'new-token', username: 'asha', role, company: 'Asha Haulage' } });
    openAs(null, '/login');
    fireEvent.change(screen.getByPlaceholderText('Enter username'), { target: { value: 'asha' } });
    fireEvent.change(screen.getByPlaceholderText('Enter password'), { target: { value: 'secret' } });
    clickButton('Login');
    await expectPath(home);
    expect(localStorage.getItem('token')).toBe('new-token');
    expect(screen.getByText('Asha Haulage')).toBeInTheDocument();
  });

  test('a login saved before companies existed must log in again', async () => {
    openAs('admin', ADMIN_HOME);
    await expectPath('/login');
    expect(localStorage.getItem('token')).toBeNull();
  });

  test.each([['/login', ['Enter password']], ['/signup', ['Password', 'Confirm Password']]])(
    'passwords on %s can be shown and hidden, one box at a time', async (path, boxes) => {
      openAs(null, path);
      const inputs = boxes.map((name) => screen.getByPlaceholderText(name));
      fireEvent.change(inputs[0], { target: { value: 'secret' } });
      fireEvent.click(screen.getAllByRole('button', { name: 'Show password' })[0]);
      expect(inputs.map((input) => input.type)).toEqual(['text', 'password'].slice(0, boxes.length));
      expect(inputs[0]).toHaveValue('secret');
      clickButton('Hide password');
      expect(inputs[0]).toHaveAttribute('type', 'password');
      expect(axios.post).not.toHaveBeenCalled();
      await waitFor(() => expect(window.location.pathname).toBe(path));
    });

  test('a failed login shows the reason', async () => {
    jest.spyOn(console, 'error').mockImplementation(() => {});
    axios.post.mockRejectedValue({ response: { data: { non_field_errors: ['Invalid username or password.'] } } });
    openAs(null, '/login');
    clickButton('Login');
    expect(await screen.findByText('Invalid username or password.')).toBeInTheDocument();
    expect(localStorage.getItem('token')).toBeNull();
  });

  test.each([['driver', DRIVER_HOME], ['owner', ADMIN_HOME]])('%s can log out', async (role, home) => {
    openAs(role, home);
    clickButton('Logout');
    await expectPath('/login');
    expect(localStorage.getItem('user')).toBeNull();
    expect(localStorage.getItem('token')).toBeNull();
  });

  test.each([['driver', DRIVER_HOME], ['owner', ADMIN_HOME]])('%s with a rejected token must log in again', async (role, home) => {
    jest.spyOn(console, 'error').mockImplementation(() => {});
    axios.get.mockRejectedValue({ response: { status: 401 } });
    openAs(role, home);
    await expectPath('/login');
    expect(localStorage.getItem('token')).toBeNull();
  });

  test('a server problem does not log people out', async () => {
    axios.get.mockRejectedValue(new Error('Network Error'));
    openAs('driver', DRIVER_HOME);
    expect(await screen.findByText(/could not load your latest details/)).toBeInTheDocument();
    expect(window.location.pathname).toBe(DRIVER_HOME);
    expect(localStorage.getItem('token')).toBe('test-token');
  });
});

describe('sidebar', () => {
  const setScreenWidth = (width) => { window.innerWidth = width; };
  const menuButton = (name) => screen.queryByRole('button', { name });

  afterEach(() => setScreenWidth(1024));

  test.each([['driver', DRIVER_HOME, 'Driver portal'], ['owner', ADMIN_HOME, 'Admin portal']])(
    '%s has a menu with working links on every page', async (role, home, badge) => {
      openAs(role, home);
      expect(screen.getByText(badge)).toBeInTheDocument();
      expect(screen.queryByRole('link', { name: 'About' })).toBeNull(); // its group is closed
      clickButton('Account and help');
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

  test('the group with the open page is open, and dispatchers get no money pages', async () => {
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.endsWith('/office/drivers/') ? Promise.resolve({ data: { drivers: [], without_profile: [] } }) : others?.(url) ?? Promise.resolve({ data: [] })));
    openAs('dispatcher', '/fleet');
    expect(screen.getByRole('link', { name: 'Fleet' })).toHaveAttribute('aria-current', 'page');
    expect(screen.queryByRole('link', { name: 'Drivers' })).toBeNull();
    clickButton('People and places');
    expect(screen.queryByRole('link', { name: 'Team' })).toBeNull();
    clickLink('Drivers');
    await expectPath('/drivers');
    expect(screen.queryByRole('link', { name: 'Fleet' })).toBeNull(); // closed again
    expect(screen.queryByRole('button', { name: 'Money' })).toBeNull();
  });

  test('the search box finds pages and records, and Enter opens the first', async () => {
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.includes('/office/search/')
      ? Promise.resolve({ data: [{ kind: 'Truck', name: 'KDA 123A', text: 'Scania R450', link: '/maintenance/5' }] }) : others?.(url) ?? Promise.resolve({ data: [] })));
    openAs('dispatcher', '/fleet');
    const box = screen.getByRole('searchbox', { name: /Search trips/ });
    fireEvent.focus(box);
    fireEvent.change(box, { target: { value: 'maint' } });
    expect(within(box.closest('form')).getByRole('link', { name: /Maintenance/ })).toHaveAttribute('href', '/maintenance');
    fireEvent.change(box, { target: { value: 'invoices' } });
    expect(within(box.closest('form')).queryByRole('link', { name: /Invoices/ })).toBeNull(); // only for owners
    fireEvent.change(box, { target: { value: 'kda 1' } });
    expect(await screen.findByRole('link', { name: /KDA 123A.*Scania R450.*Truck/ })).toHaveAttribute('href', '/maintenance/5');
    expect(axios.get.mock.calls.filter(([url]) => url.includes('/office/search/')).map(([url]) => url)).toEqual(['http://localhost:8000/api/office/search/?q=kda+1']);
    fireEvent.submit(box.form);
    await expectPath('/maintenance/5');
    expect(box).toHaveValue('');
  });

  test('drivers have no search box, and do not see the admin items', () => {
    openAs('driver', '/about');
    expect(screen.queryByRole('searchbox')).toBeNull();
    expect(screen.queryByRole('link', { name: 'Fleet' })).toBeNull();
  });

  test('can be closed and opened again', () => {
    openAs('driver', '/about');
    clickButton('Close menu');
    expect(menuButton('Close menu')).toBeNull();
    clickButton('Open menu');
    expect(menuButton('Close menu')).toBeInTheDocument();
  });

  test('on phones it starts closed, and closes after choosing a link', async () => {
    setScreenWidth(400);
    openAs('driver', '/about');
    clickButton('Open menu');
    clickLink('Contact Us');
    await expectPath('/contact');
    expect(menuButton('Open menu')).toBeInTheDocument();
  });

  test('logging out from any page goes to login', async () => {
    openAs('driver', '/about');
    clickButton('Logout');
    await expectPath('/login');
    expect(localStorage.getItem('token')).toBeNull();
  });
});

describe('driver profile', () => {
  const profile = {
    username: 'asha', firstname: 'Asha', lastname: 'Test', email: 'asha@example.com',
    phone: null, city: null, state: null, role: 'driver',
  };
  beforeEach(() => axios.get.mockResolvedValue({ data: profile }));

  test('opens from the menu and shows the saved details', async () => {
    openAs('driver', '/about');
    clickLink('Profile');
    await expectPath('/profile');
    expect(await screen.findByLabelText('First name')).toHaveValue('Asha');
    expect(screen.getByLabelText('City')).toHaveValue('');
  });

  test('saves changes using the login token', async () => {
    axios.put.mockImplementation((url, details) => Promise.resolve({ data: { ...profile, ...details } }));
    openAs('driver', '/profile');
    fireEvent.change(await screen.findByLabelText('City'), { target: { value: 'Mombasa' } });
    clickButton('Save changes');
    expect(await screen.findByText('Your profile has been saved.')).toBeInTheDocument();
    const [url, details, options] = axios.put.mock.calls[0];
    expect(url).toBe('http://localhost:8000/api/profile/');
    expect(details).toEqual({
      firstname: 'Asha', lastname: 'Test', phone: '', city: 'Mombasa', state: '',
    });
    expect(options.headers.Authorization).toBe('Token test-token');
  });

  test('shows the reason next to a field Django rejects, and keeps what was typed', async () => {
    axios.put.mockRejectedValue({ response: { status: 400, data: { phone: ['Too long.'] } } });
    openAs('driver', '/profile');
    fireEvent.change(await screen.findByLabelText('Phone'), { target: { value: '123' } });
    clickButton('Save changes');
    expect(await screen.findByText('Too long.')).toBeInTheDocument();
    expect(screen.getByLabelText('Phone')).toHaveValue('123');
  });

  test('says so when the profile cannot be loaded', async () => {
    axios.get.mockRejectedValue(new Error('Network Error'));
    openAs('driver', '/profile');
    expect(await screen.findByText(/could not load your profile/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save changes' })).toBeNull();
  });

  test('a rejected token while saving goes to login', async () => {
    axios.put.mockRejectedValue({ response: { status: 401 } });
    openAs('driver', '/profile');
    await screen.findByLabelText('City');
    clickButton('Save changes');
    await expectPath('/login');
  });
});

// A trip page asks for the trip, its duty log and its fuel separately. The trip list is empty here.
const noLog = {
  now: '2026-02-05T15:00:00Z', can_change: false, my_status: null, country: 'Kenya', hours: null,
  people: [{ id: 1, name: 'Asha Test', is_me: true, changes: [] }],
};
const noFuel = {
  can_add: false, has_truck: true, units: { volume: 'litres', distance: 'km' }, currencies: ['KES', 'USD'],
  currency: 'KES', last_odometer: null, fill_ups: [], total_volume: 0, total_costs: [], consumption: null,
};
const giveTrip = (trip, log = noLog, fuel = noFuel) =>
  axios.get.mockImplementation((url) => {
    if (url.endsWith('/trips/')) return Promise.resolve({ data: [] });
    if (url.endsWith('/duty/')) return Promise.resolve({ data: log });
    return Promise.resolve({ data: url.endsWith('/fuel/') ? fuel : trip });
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
    distance: { value: 772.5, unit: 'km' }, estimated_duration_hours: null, fuel_stops_required: 0,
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
  // The value shown under a label in one section, e.g. fact('Truck', 'Insurance')
  const fact = (section, label) =>
    within(within(screen.getByRole('heading', { name: section }).closest('section')).getByText(label).closest('div'))
      .getByRole('definition').textContent;

  test.each(['View my trips', 'My Trips'])('"%s" on the home page opens it', async (link) => {
    openAs('driver', DRIVER_HOME);
    clickLink(link);
    await expectPath('/trips');
    expect(await screen.findByText(/You have no trips yet/)).toBeInTheDocument();
  });

  test('lists trips by place name, and clicking one asks for its details', async () => {
    axios.get.mockResolvedValue({ data: [listed, unnamed] });
    openAs('driver', '/trips');
    const card = await screen.findByRole('link', { name: /Juja to Embu/ });
    expect(card).toHaveTextContent('In progress');
    expect(card).toHaveTextContent('Truck KDA 123A');
    expect(screen.getByRole('link', { name: /Trip 2/ })).toHaveTextContent('Status not set');

    giveTrip(full);
    fireEvent.click(card);
    await expectPath('/trips/3');
    expect(await screen.findByRole('heading', { name: 'Juja to Embu' })).toBeInTheDocument();
    expect(axios.get).toHaveBeenCalledWith('http://localhost:8000/api/trips/3/', expect.anything());
    clickLink('Back to my trips');
    await expectPath('/trips');
  });

  test('the office can edit a trip and sees its warnings', async () => {
    giveTrip({ ...full, warnings: ["KDA 123A's insurance expires on 20 Feb 2026, before this trip ends."] });
    openAs('owner', '/trips/3');
    expect(await screen.findByText(/insurance expires on/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Edit this trip' })).toHaveAttribute('href', '/trips/3/edit');
    expect(screen.getByRole('link', { name: 'Back to trips' })).toBeInTheDocument();
  });

  test('details show the journey, truck, people, client, cargo and map', async () => {
    giveTrip(full);
    openAs('driver', '/trips/3');
    await screen.findByRole('heading', { name: 'Juja to Embu' });
    expect(fact('Journey', 'From')).toBe('Juja');
    expect(fact('Journey', 'To')).toBe('Embu');
    expect(fact('Journey', 'Current location')).toBe('Not set');
    expect(fact('Journey', 'Distance')).toBe('772.5 km');
    expect(fact('Journey', 'Estimated time')).toBe('Not set');
    expect(fact('Journey', 'Fuel stops')).toBe('0'); // no stops needed, not "Not set"
    expect(fact('Truck', 'Registration number')).toBe('KDA 123A');
    expect(fact('Truck', 'Registration')).toBe('Expired Jan 10, 2026');
    expect(fact('Truck', 'Insurance')).toBe('Expires soon Feb 20, 2026');
    expect(fact('Truck', 'Inspection')).toBe('Not set');
    expect(fact('Driver', 'Name')).toBe('Asha Test');
    expect(fact('Driver', 'Licence')).toBe('Valid Jun 1, 2027');
    expect(fact('Co-driver', 'Name')).toBe('Brian Mate');
    expect(fact('Client', 'Company')).toBe('Tea Exports');
    expect(fact('Client', 'Contact person')).toBe('Not set');
    expect(screen.getByText('40 x Tea chests')).toBeInTheDocument();
    expect(screen.getByText('Weight: 2,000 kg')).toBeInTheDocument();
    expect(screen.getByText('Keep dry')).toBeInTheDocument();
    await waitFor(() => expect(onMap('ends').map((end) => [end.properties.name, ...end.geometry.coordinates])).toEqual([['Pickup', 37.02, -1.1], ['Drop-off', 37.5, -0.57]]));
  });

  test('details of a trip with nothing filled in say so', async () => {
    giveTrip({ ...full, vehicle: null, co_driver: null, client: null, cargo: [] });
    openAs('driver', '/trips/3');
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
    openAs('driver', path);
    expect(await screen.findByText(message)).toBeInTheDocument();
  });

  test.each(['/trips', '/trips/3'])('%s sends a rejected token to login', async (path) => {
    axios.get.mockRejectedValue({ response: { status: 401 } });
    openAs('driver', path);
    await expectPath('/login');
  });
});

// The least a trip can have
const point = { lat: 0, lng: 0, place: null };
const bareTrip = {
  id: 3, status: 'in_progress', pickup_time: '2026-02-05T06:00:00Z', drop_off_time: '2026-02-05T14:00:00Z',
  pickup_location: point, drop_off_location: point, current_location: point,
  vehicle: null, driver: { name: 'Asha Test' }, co_driver: null, client: null, cargo: [],
};

describe('duty log', () => {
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
    giveTrip(bareTrip, { ...log, ...changes });
    openAs('driver', '/trips/3');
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
    axios.post.mockImplementation(() => { giveTrip(bareTrip, { ...log, my_status: 'off_duty' }); return Promise.resolve({ data: {} }); });
    await openLog();
    expect(screen.getByRole('button', { name: 'Driving' })).toBeDisabled();
    clickButton('Off duty');
    expect(await screen.findByText('Your status has been saved.')).toBeInTheDocument();
    expect(axios.post).toHaveBeenLastCalledWith(
      'http://localhost:8000/api/trips/3/duty/', { status: 'off_duty', lat: -1.2, lng: 36.8 },
      { headers: { Authorization: 'Token test-token' }, timeout: 20000 },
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

describe('fuel', () => {
  const fuel = {
    ...noFuel, can_add: true, last_odometer: 1500, total_volume: 350,
    total_costs: [{ currency: 'KES', cost: '42000.00' }, { currency: 'USD', cost: '10.50' }],
    consumption: { value: 30, unit: 'litres per 100 km', distance: 500 },
    fill_ups: [
      { id: 1, filled_at: '2026-02-05T06:00:00Z', volume: 250, odometer: 1000, cost: '42000.00', currency: 'KES', full_tank: true, place: 'Voi', added_by: 'Asha' },
      { id: 2, filled_at: '2026-02-05T09:00:00Z', volume: 100, odometer: 1500, cost: '10.50', currency: 'USD', full_tank: false, place: '', added_by: null },
    ],
  };
  const openFuel = async (changes = {}) => {
    giveTrip(bareTrip, noLog, { ...fuel, ...changes });
    openAs('driver', '/trips/3');
    await waitFor(() => expect(screen.queryByText('Loading fuel...')).toBeNull());
    await screen.findByRole('heading', { name: 'Fuel' });
    await waitFor(() => expect(screen.queryByText('Loading the log...')).toBeNull());
  };
  const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

  test('shows totals, consumption and each fill-up', async () => {
    await openFuel();
    expect(screen.getByText('350 litres')).toBeInTheDocument();
    expect(screen.getByText(/KES\s42,000\.00 \+ USD\s10\.50/)).toBeInTheDocument();
    expect(screen.getByText('30 litres per 100 km')).toBeInTheDocument();
    expect(screen.getByText(/Measured over 500 km/)).toBeInTheDocument();
    expect(screen.getByText(/250 litres for KES\s42,000\.00, near Voi, at 1,000 km \(Asha\)/)).toBeInTheDocument();
    expect(screen.getByText(/100 litres for USD\s10\.50, at 1,500 km, part fill/)).toBeInTheDocument();
  });

  test('saves a fill-up in the units of the truck, then clears the form', async () => {
    axios.post.mockImplementation(() => { giveTrip(bareTrip, noLog, { ...fuel, total_volume: 480 }); return Promise.resolve({ data: {} }); });
    await openFuel({ units: { volume: 'US gallons', distance: 'miles' } });
    type('Fuel added (US gallons)', '130.5');
    type('Odometer (miles)', '1800');
    type('Total cost', '400');
    type('Currency', 'USD');
    fireEvent.click(screen.getByLabelText('I filled the tank to the top'));
    clickButton('Add fill-up');
    expect(await screen.findByText('Your fill-up has been saved.')).toBeInTheDocument();
    expect(axios.post).toHaveBeenLastCalledWith(
      'http://localhost:8000/api/trips/3/fuel/',
      { volume: '130.5', odometer: '1800', cost: '400', currency: 'USD', full_tank: false, phone_key: expect.any(String) },
      { headers: { Authorization: 'Token test-token' }, timeout: 20000 },
    );
    expect(screen.getByText('480 litres')).toBeInTheDocument();
    expect(screen.getByLabelText('Odometer (km)')).toHaveValue(null);
    expect(screen.getByLabelText('Currency')).toHaveValue('USD');
  });

  test('a stop, its place and the receipt go with the fill-up', async () => {
    const at = { coords: { latitude: -3.39, longitude: 38.57 } };
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition: (ok) => ok(at) } });
    shrinkPhoto.mockResolvedValue('data:image/jpeg;base64,small');
    await openFuel();
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.includes('/fuel/here/') ? Promise.resolve({ data: { station: { name: 'Total Voi', metres: 40 } } }) : others(url)));
    clickButton('I have stopped for fuel');
    expect(await screen.findByText(/You are at Total Voi/)).toBeInTheDocument();
    type('Fuel added (litres)', '100');
    type('Odometer (km)', '1800');
    type('Total cost', '20000');
    type('Receipt number (if it has one)', ' A-7 ');
    fireEvent.change(screen.getByLabelText('Photo of the receipt'), { target: { files: [new File(['x'], 'r.png', { type: 'image/png' })] } });
    expect(await screen.findByAltText('Your receipt')).toBeInTheDocument();
    axios.post.mockResolvedValue({ data: {} });
    clickButton('Add fill-up');
    expect(await screen.findByText('Your fill-up has been saved.')).toBeInTheDocument();
    const [, body, config] = axios.post.mock.calls.pop();
    expect(body).toMatchObject({ receipt: 'data:image/jpeg;base64,small', receipt_number: 'A-7', stopped_seconds: expect.any(Number), stopped_lat: -3.39, stopped_lng: 38.57, lat: -3.39, lng: 38.57 });
    expect(config.timeout).toBe(90000);
    expect(screen.queryByAltText('Your receipt')).toBeNull();
    expect(screen.getByRole('button', { name: 'I have stopped for fuel' })).toBeInTheDocument(); // the stop is over
    delete navigator.geolocation;
  });

  test('a driver sees the checks and adds a receipt later', async () => {
    const checks = [{ about: 'receipt', level: 'missing', text: 'No receipt yet.' }, { about: 'place', level: 'check', text: 'We know no fuel station within 1 km.' }];
    const more = { checks, receipts: [], receipt_number: '', can_add_receipt: true, checked: { by: 'Mary', at: '2026-02-06T08:00:00Z', note: 'Our own tank' } };
    shrinkPhoto.mockResolvedValue('data:image/jpeg;base64,late');
    await openFuel({ fill_ups: [{ ...fuel.fill_ups[0], ...more }] });
    expect(screen.getByText(/We know no fuel station within 1 km/)).toBeInTheDocument();
    expect(screen.getByText(/Checked by Mary.*Our own tank/)).toBeInTheDocument();
    axios.post.mockResolvedValue({ data: {} });
    fireEvent.change(screen.getByLabelText('Add the receipt'), { target: { files: [new File(['x'], 'r.png')] } });
    expect(await screen.findByText('The receipt has been added.')).toBeInTheDocument();
    expect(axios.post.mock.calls.pop().slice(0, 2)).toEqual(['http://localhost:8000/api/fuel/1/receipt/', { receipt: 'data:image/jpeg;base64,late' }]);
  });

  test('the office looks at a receipt and says what it found', async () => {
    const one = {
      id: 5, truck: 'KDA 123A', driver: 'Asha Test', trip: 3, filled_at: '2026-02-05T06:00:00Z', sent_at: null, place: 'Voi', volume: 300, unit: 'litres',
      odometer: 1500, distance_unit: 'km', cost: '60000.00', currency: 'KES', location: { lat: -3.39, lng: 38.57 }, receipts: [8], receipt_number: '',
      checks: [{ about: 'receipt', level: 'check', text: 'The same photo is on another fill-up.' }], checked: null,
    };
    URL.createObjectURL = jest.fn(() => 'blob:receipt');
    URL.revokeObjectURL = jest.fn();
    let list = [one];
    axios.get.mockImplementation((url) => Promise.resolve({ data: url.includes('/api/office/fuel/')
      ? { fill_ups: list, more: false, days: 60, counts: { check: list.length, missing: 0, all: 1 } } : url.includes('/receipts/8/') ? new Blob(['x']) : {} }));
    openAs('dispatcher', '/fuel');
    expect(await screen.findByText('The same photo is on another fill-up.')).toBeInTheDocument();
    clickButton('See the receipt');
    expect(await screen.findByAltText('Receipt 1, opens in full size')).toHaveAttribute('src', 'blob:receipt');
    fireEvent.change(screen.getByLabelText(/What did you find out/), { target: { value: 'Sent twice by mistake' } });
    axios.post.mockImplementation(() => { list = []; return Promise.resolve({ data: {} }); });
    clickButton('Mark as checked');
    expect(await screen.findByText(/Nothing to check/)).toBeInTheDocument();
    expect(axios.post.mock.calls.pop().slice(0, 2)).toEqual(['http://localhost:8000/api/office/fuel/5/', { note: 'Sent twice by mistake' }]);
  });

  test('shows a mistake under its box and keeps what was typed', async () => {
    axios.post.mockRejectedValue({ response: { status: 400, data: { odometer: ['This truck was already at 1,500 km.'] } } });
    await openFuel();
    type('Odometer (km)', '900');
    fireEvent.submit(screen.getByRole('button', { name: 'Add fill-up' }).closest('form'));
    expect(await screen.findByText('This truck was already at 1,500 km.')).toBeInTheDocument();
    expect(screen.getByLabelText('Odometer (km)')).toHaveValue(900);
    expect(screen.getByLabelText('Odometer (km)')).toHaveAttribute('aria-invalid', 'true');
  });

  test('a trip without a truck says why fuel cannot be added', async () => {
    await openFuel({ ...noFuel, has_truck: false });
    expect(screen.getByText(/once this trip has a truck/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add fill-up' })).toBeNull();
  });

  test('says when consumption is not known yet', async () => {
    await openFuel({ consumption: null });
    expect(screen.getByText('Not known yet')).toBeInTheDocument();
  });
});

describe('signing up', () => {
  const boxes = {
    'First name': 'Asha', 'Last name': 'Test', Username: 'asha1', Email: 'a@example.com',
    Password: 'secret', 'Confirm Password': 'secret',
  };
  const person = {
    firstname: 'Asha', lastname: 'Test', username: 'asha1', email: 'a@example.com',
    password: 'secret', confirm_password: 'secret',
  };
  const type = (name, value) => fireEvent.change(screen.getByPlaceholderText(name), { target: { value } });
  const fillIn = () => Object.entries(boxes).forEach(([name, value]) => type(name, value));

  beforeEach(() => {
    window.alert = jest.fn();
    axios.get.mockResolvedValue({ data: [{ code: 'KE', name: 'Kenya' }, { code: 'US', name: 'United States' }] });
  });

  test('without an invite starts a company', async () => {
    axios.post.mockResolvedValue({ status: 201, data: {} });
    openAs(null, '/signup');
    await screen.findByRole('option', { name: 'Kenya' });
    fillIn();
    type('Company name', 'Asha Haulage');
    fireEvent.change(screen.getByLabelText(/Company Country/), { target: { value: 'KE' } });
    clickButton('Sign Up');
    await expectPath('/login');
    expect(axios.post).toHaveBeenLastCalledWith(
      'http://localhost:8000/api/SignupForm/', { ...person, company_name: 'Asha Haulage', company_country: 'KE' },
    );
  });

  test('with an invite joins that company', async () => {
    axios.post.mockResolvedValueOnce({ data: { company: 'Tea Movers', role: 'driver', name: 'Asha' } });
    axios.post.mockResolvedValueOnce({ status: 201, data: {} });
    openAs(null, '/signup#invite=abc-123');
    expect(await screen.findByText('Tea Movers')).toBeInTheDocument();
    expect(axios.post).toHaveBeenLastCalledWith('http://localhost:8000/api/invite/', { invite: 'abc-123' });
    expect(screen.queryByPlaceholderText('Company name')).toBeNull();
    fillIn();
    clickButton('Sign Up');
    await expectPath('/login');
    expect(axios.post).toHaveBeenLastCalledWith(
      'http://localhost:8000/api/SignupForm/', { ...person, invite: 'abc-123' },
    );
  });

  test('a bad invite says so and shows no form', async () => {
    axios.post.mockRejectedValue({ response: { status: 404, data: { detail: 'This invite has expired.' } } });
    openAs(null, '/signup#invite=old');
    expect(await screen.findByText('This invite has expired.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Sign Up' })).toBeNull();
  });
});

describe('notifications', () => {
  const items = [
    { id: 1, kind: 'new_trip', is_read: false, link: '/trips/3', pickup: 'Juja', drop_off: 'Embu', time: '2026-02-05T08:00:00Z' },
    { id: 2, kind: 'late_finish', is_read: false, link: '/trips/4', pickup: 'Thika', drop_off: null, time: '2026-02-05T08:00:00Z' },
    { id: 3, kind: 'paper', is_read: true, link: '/fleet', name: 'KDA 123A', document: 'insurance', expiry: { date: '2026-01-10', status: 'expired' } },
  ];
  const bellHas = (data, others) => axios.get.mockImplementation((url) => (
    url.endsWith('/notifications/') ? Promise.resolve({ data }) : others?.() || new Promise(() => {})
  ));
  const readCalls = () => axios.post.mock.calls.filter(([url]) => url.endsWith('/api/notifications/')).map(([, body]) => body);

  beforeEach(() => axios.post.mockReset().mockResolvedValue({ data: {} }));

  test('the bell shows the number on every page and opens the list', async () => {
    bellHas({ unread: 2, total: 3, items });
    openAs('driver', '/about');
    fireEvent.click(await screen.findByRole('link', { name: '2 unread notifications' }));
    await expectPath('/notifications');
    expect(screen.getByRole('link', { name: /New trip: Juja to Embu.*Pickup.*Unread/ })).toHaveAttribute('href', '/trips/3');
    expect(screen.getByRole('link', { name: /Past its drop-off time: Thika to Unnamed place/ })).toBeInTheDocument();
    const paper = screen.getByRole('link', { name: /KDA 123A: insurance.*Expired/ });
    expect(paper).toHaveAttribute('href', '/fleet');
    expect(paper).not.toHaveTextContent('Unread');
  });

  test('opening one marks only that one as read', async () => {
    bellHas({ unread: 2, total: 3, items });
    openAs('driver', '/notifications');
    fireEvent.click(await screen.findByRole('link', { name: /New trip/ }));
    await expectPath('/trips/3');
    expect(readCalls()).toEqual([{ ids: [1] }]);
  });

  test('all can be marked as read', async () => {
    bellHas({ unread: 2, total: 3, items });
    openAs('driver', '/notifications');
    await screen.findByRole('button', { name: 'Mark all as read' });
    bellHas({ unread: 0, total: 3, items: items.map((item) => ({ ...item, is_read: true })) });
    clickButton('Mark all as read');
    expect(await screen.findByRole('link', { name: 'No unread notifications' })).toBeInTheDocument();
    expect(readCalls()).toEqual([{ ids: [1, 2] }]);
    expect(screen.queryByRole('button', { name: 'Mark all as read' })).toBeNull();
  });

  test('a failure to mark as read is shown', async () => {
    bellHas({ unread: 2, total: 40, items });
    axios.post.mockRejectedValue(new Error('Network Error'));
    openAs('driver', '/notifications');
    expect(await screen.findByText(/Showing the first 3 of 40/)).toBeInTheDocument();
    clickButton('Mark all as read');
    expect(await screen.findByText(/could not mark that as read/)).toBeInTheDocument();
  });

  test('says when there is nothing', async () => {
    openAs('owner', '/notifications');
    expect(await screen.findByText(/All clear/)).toBeInTheDocument();
  });

  test('an answer that arrives after logging out is not shown to the next person', async () => {
    let answer;
    axios.get.mockImplementation((url) => (url.endsWith('/notifications/')
      ? new Promise((resolve) => { answer = resolve; }) : new Promise(() => {})));
    openAs('driver', '/about');
    clickButton('Logout');
    await expectPath('/login');
    const late = answer;
    axios.post.mockResolvedValue({ data: { token: 'new', username: 'other', role: 'driver', company: 'Asha Haulage' } });
    fireEvent.change(screen.getByPlaceholderText('Enter username'), { target: { value: 'other' } });
    fireEvent.change(screen.getByPlaceholderText('Enter password'), { target: { value: 'secret' } });
    clickButton('Login');
    await expectPath(DRIVER_HOME);
    await act(async () => late({ data: { unread: 2, total: 3, items } }));
    expect(screen.getByRole('link', { name: 'No unread notifications' })).toBeInTheDocument();
  });
});

describe('the cab', () => {
  const place = (name, lat, lng) => ({ place: name, lat, lng });
  const trip = {
    id: 3, status: 'in_progress', pickup_location: place('Juja', 0, 0), drop_off_location: place('Embu', 0, 10),
    last_seen: { ...place('Thika', 0, 4), at: '2026-02-05T09:00:00Z' }, pickup_time: '2026-02-05T06:00:00Z',
    drop_off_time: '2026-02-05T18:00:00Z', vehicle: 'KDA 123A', client: 'Tea Exports', is_late: false,
    distance: { value: 120, unit: 'km' },
  };
  const cab = {
    ...quietCab, trip, country: 'Kenya', duty: { status: 'driving', since: '2026-02-05T10:00:00Z', is_this_trip: true },
    hours: { rules: 'Kenya', driving_left_minutes: 120, limits: [
      { label: 'Driving in 24 hours', limit_minutes: 480, left_minutes: 360 },
      { label: 'Driving before a 1-hour rest', limit_minutes: 240, left_minutes: 120 },
    ] },
    recent_duty: [{ id: 1, status: 'driving', started_at: '2026-02-05T10:00:00Z', ended_at: null }],
    lights: [{ label: 'Truck insurance', expiry: { date: '2026-01-10', status: 'expired' } }],
  };
  const openCab = (data) => {
    axios.get.mockResolvedValue({ data });
    openAs('driver', DRIVER_HOME);
  };

  test('shows hours left, the trip as a road, and warning lights', async () => {
    openCab(cab);
    expect(await screen.findByRole('img', { name: 'Driving time left: 2h 0m' })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Road from Juja to Embu, about 40% done' })).toBeInTheDocument();
    expect(screen.getByText('120 km')).toBeInTheDocument();
    expect(screen.getByText('Truck insurance').closest('li')).toHaveTextContent('Expired');
    expect(screen.getAllByText('2h 0m').length).toBeGreaterThan(1); // also driven today
    expect(screen.getByRole('link', { name: 'Open this trip' })).toHaveAttribute('href', '/trips/3');
  });

  test('a duty button saves and loads the dashboard again', async () => {
    openCab(cab);
    expect(await screen.findByRole('button', { name: 'Driving' })).toHaveAttribute('aria-pressed', 'true');
    axios.post.mockResolvedValue({ data: {} });
    axios.get.mockResolvedValue({ data: { ...cab, duty: { ...cab.duty, status: 'off_duty' } } });
    clickButton('Off duty');
    await waitFor(() => expect(screen.getByRole('button', { name: 'Off duty' })).toHaveAttribute('aria-pressed', 'true'));
    expect(axios.post.mock.calls.pop().slice(0, 2)).toEqual(['http://localhost:8000/api/trips/3/duty/', { status: 'off_duty' }]);
  });

  test('says what to do without a trip or a profile', async () => {
    openCab(quietCab);
    expect(await screen.findByText(/No trips are waiting for you/)).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Driving time left: not known' })).toBeInTheDocument();
    cleanup();
    openCab({ ...quietCab, has_profile: false });
    expect(await screen.findByRole('link', { name: 'Open my profile' })).toHaveAttribute('href', '/profile');
  });
});

describe('passwords', () => {
  const API = 'http://localhost:8000/api/password';
  const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

  test('changing it keeps this device logged in with the new token', async () => {
    openAs('driver', '/about');
    clickLink('Change Password');
    axios.post.mockRejectedValueOnce({ response: { status: 400, data: { current_password: ['That is not your current password.'] } } });
    type('Current password', 'old');
    type('New password', 'Tanker-41');
    type('Type it again', 'Tanker-41');
    clickButton('Change password');
    expect(await screen.findByText('That is not your current password.')).toBeInTheDocument();

    axios.post.mockResolvedValueOnce({ data: { token: 'fresh' } });
    clickButton('Change password');
    expect(await screen.findByText(/Your password has been changed/)).toBeInTheDocument();
    expect(axios.post.mock.calls.pop().slice(0, 2)).toEqual([`${API}/change/`, {
      current_password: 'old', new_password: 'Tanker-41', confirm_password: 'Tanker-41',
    }]);
    expect(localStorage.getItem('token')).toBe('fresh');
    expect(JSON.parse(localStorage.getItem('user'))).toMatchObject({ role: 'driver', token: 'fresh' });
  });

  test('forgetting it: asks for a link', async () => {
    axios.post.mockResolvedValue({ data: { message: 'If we know that username, we have sent a link.' } });
    openAs(null, '/login');
    clickLink('Forgot your password?');
    type('Your username or email', 'asha');
    clickButton('Send me a link');
    expect(await screen.findByText(/we have sent a link/)).toBeInTheDocument();
    expect(axios.post).toHaveBeenLastCalledWith(`${API}/forgot/`, { account: 'asha' });
  });

  test('forgetting it: the link from the email sets a new one', async () => {
    openAs('driver', '/reset-password#uid=Mg&token=abc-1');
    axios.post.mockRejectedValueOnce({ response: { status: 400, data: { detail: 'This link has expired.' } } });
    type('New password', 'Tanker-41');
    type('Type it again', 'Tanker-41');
    clickButton('Save new password');
    expect(await screen.findByText('This link has expired.')).toBeInTheDocument();

    axios.post.mockResolvedValueOnce({ data: { message: 'You can log in now.' } });
    clickButton('Save new password');
    expect(await screen.findByText('You can log in now.')).toBeInTheDocument();
    expect(axios.post.mock.calls.pop().slice(0, 2)).toEqual([`${API}/reset/`, {
      uid: 'Mg', token: 'abc-1', new_password: 'Tanker-41', confirm_password: 'Tanker-41',
    }]);
    await waitFor(() => expect(localStorage.getItem('token')).toBeNull());
    clickLink('Go to login');
    await expectPath('/login');
  });
});

describe('confirming the email', () => {
  const API = 'http://localhost:8000/api/email';
  const giveEmail = (account) => axios.get.mockImplementation((url) => Promise.resolve({ data: url === `${API}/` ? account : {} }));
  const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

  test('a reminder leads to a page that sends the link', async () => {
    giveEmail({ email: 'asha@example.com', is_confirmed: false });
    openAs('driver', '/about');
    fireEvent.click(await screen.findByRole('link', { name: 'Confirm it' }));
    await expectPath('/email');
    axios.post.mockResolvedValue({ data: { email: 'asha@example.com', is_confirmed: false } });
    clickButton('Send me a link');
    expect(await screen.findByText(/sent a link to asha@example.com/)).toBeInTheDocument();
    expect(axios.post.mock.calls.pop()[0]).toBe(`${API}/send/`);
  });

  test('no reminder once it is confirmed', async () => {
    giveEmail({ email: 'asha@example.com', is_confirmed: true });
    openAs('driver', '/email');
    expect(await screen.findByText('Confirmed')).toBeInTheDocument();
    expect(screen.queryByText(/Please confirm your email/)).toBeNull();
  });

  test('changing it asks for the password', async () => {
    giveEmail({ email: '', is_confirmed: false });
    openAs('owner', '/email');
    expect(await screen.findByRole('link', { name: 'Add it' })).toBeInTheDocument();
    type('Your email', 'new@example.com');
    type('Your password', 'secret');
    axios.put.mockResolvedValue({ data: { email: 'new@example.com', is_confirmed: false } });
    clickButton('Add email');
    expect(await screen.findByText(/sent a link to new@example.com/)).toBeInTheDocument();
    expect(axios.put.mock.calls.pop().slice(0, 2)).toEqual([`${API}/`, { email: 'new@example.com', current_password: 'secret' }]);
    expect(screen.getByLabelText('Your password')).toHaveValue('');
  });

  test('the link from the email confirms it', async () => {
    axios.post.mockResolvedValue({ data: { message: 'Your email is confirmed.' } });
    openAs(null, '/confirm-email#token=abc:1:x');
    expect(axios.post).not.toHaveBeenCalled();
    clickButton('Yes, this is my email');
    expect(await screen.findByText('Your email is confirmed.')).toBeInTheDocument();
    expect(axios.post).toHaveBeenLastCalledWith(`${API}/confirm/`, { token: 'abc:1:x' });
  });
});

describe('team page', () => {
  const member = (id, name, more = {}) => ({
    id, name, username: name.toLowerCase(), email: '', role: 'driver', is_active: true, is_me: false, can_change: true, ...more,
  });
  const team = {
    company: 'Asha Haulage',
    members: [member(1, 'Asha', { role: 'owner', is_me: true, can_change: false }), member(2, 'Brian')],
    invites: [{ id: 9, name: 'Chebet', role: 'dispatcher', expires_at: '2026-12-31T10:00:00Z' }],
  };
  const openTeam = async () => {
    axios.get.mockResolvedValue({ data: team });
    openAs('owner', '/team');
    await screen.findByText('People');
  };

  test('is in the menu for owners only', async () => {
    openAs('dispatcher', '/about');
    expect(screen.queryByRole('link', { name: 'Team' })).toBeNull();
  });

  test('shows people and invites, and cannot remove yourself', async () => {
    await openTeam();
    expect(screen.getByText('Asha (you)')).toBeInTheDocument();
    expect(screen.getByText('Dispatcher, until Dec 31, 2026')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /Remove access/ })).toHaveLength(1);
  });

  test('creates an invite link that opens the signup page', async () => {
    axios.post.mockResolvedValue({ data: { id: 10, name: 'Dalia', role: 'driver', token: 'tok-1' } });
    await openTeam();
    fireEvent.change(screen.getByLabelText('Their name'), { target: { value: 'Dalia' } });
    clickButton('Create invite link');
    expect(await screen.findByLabelText(/Send this link to Dalia/)).toHaveValue('http://localhost/signup#invite=tok-1');
    expect(axios.post.mock.calls.pop().slice(0, 2)).toEqual([
      'http://localhost:8000/api/team/invites/', { name: 'Dalia', role: 'driver' },
    ]);
  });

  test('asks before removing access', async () => {
    axios.patch.mockResolvedValue({ data: {} });
    window.confirm = jest.fn(() => false);
    await openTeam();
    clickButton('Remove access for Brian');
    expect(axios.patch).not.toHaveBeenCalled();
    window.confirm = jest.fn(() => true);
    clickButton('Remove access for Brian');
    expect(await screen.findByText('Brian no longer has access.')).toBeInTheDocument();
    expect(axios.patch.mock.calls[0].slice(0, 2)).toEqual(['http://localhost:8000/api/team/2/', { is_active: false }]);
  });

  test('cancels an invite', async () => {
    axios.delete.mockResolvedValue({});
    await openTeam();
    clickButton('Cancel invite for Chebet');
    expect(await screen.findByText('The invite for Chebet was cancelled.')).toBeInTheDocument();
    expect(axios.delete.mock.calls[0][0]).toBe('http://localhost:8000/api/team/invites/9/');
  });
});

describe('office pages', () => {
  const API = 'http://localhost:8000/api/office';
  const truck = {
    id: 5, registration_number: 'KDA 123A', registration_country: 'KE', country_name: 'Kenya', make: 'Scania',
    model: 'R450', year: null, vehicle_type: 'tractor', capacity_kg: null, registration_expiry: '2026-01-10',
    insurance_expiry: null, inspection_expiry: null,
    expiries: { registration_expiry: { date: '2026-01-10', status: 'expired' }, insurance_expiry: null, inspection_expiry: null },
  };
  const driver = (id, name, more = {}) => ({
    id, name, email: 'a@example.com', phone: null, city: null, state: null, licence_number: '', licence_country: null,
    licence_expiry: null, can_drive: true, expiries: { licence_expiry: null }, ...more,
  });
  const client = { id: 7, company_name: 'Tea Exports', contact_person: '', phone: '', email: '', free_waiting_minutes: 120 };
  const place = (name) => ({ lat: 0, lng: 0, place: name });
  const saved = {
    id: 3, status: 'planned', pickup_location: place('Juja'), drop_off_location: place('Embu'),
    pickup_time: '2030-01-01T06:00:00Z', drop_off_time: '2030-01-01T14:00:00Z',
    driver: 1, co_driver: null, vehicle: 5, client: null, distance: 772.5,
    cargo: [{ description: 'Tea chests', quantity: 40, weight_kg: null, notes: '' }],
  };
  const answers = {
    'vehicles/': [truck], 'clients/': [client], 'trips/3/': saved, 'units/': { distance: 'km' },
    'drivers/': { drivers: [driver(1, 'Asha Test'), driver(2, 'Brian Mate'), driver(4, 'Old Hand', { can_drive: false })], without_profile: ['newbie'] },
    'trips/?show=open&page=1': { trips: [{ ...saved, driver: 'Asha Test', vehicle: 'KDA 123A' }], more: true },
    'trips/?show=open&page=2': { trips: [], more: false },
    'trips/?show=closed&page=1': { trips: [], more: false },
    'towns/?q=Emb': [{ id: 11, name: 'Embu, Embu County, Kenya' }], 'towns/?q=Juj': [{ id: 12, name: 'Juja, Kiambu, Kenya' }],
  };
  const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const chooseTown = async (label, typed, name) => {
    type(label, typed);
    fireEvent.click(await screen.findByRole('button', { name }));
    expect(screen.getByLabelText(label)).toHaveValue(name);
  };
  const sent = (method) => axios[method].mock.calls.pop().slice(0, 2);

  beforeEach(() => axios.get.mockImplementation((url) => {
    if (url.endsWith('/countries/')) return Promise.resolve({ data: [{ code: 'KE', name: 'Kenya' }] });
    const answer = answers[url.replace(`${API}/`, '')];
    return answer ? Promise.resolve({ data: answer }) : Promise.reject(new Error(`No answer for ${url}`));
  }));

  test('home says when there is nothing to do', async () => {
    axios.get.mockResolvedValue({ data: quietDay });
    openAs('dispatcher', ADMIN_HOME);
    expect(await screen.findByText('No trips are in progress.')).toBeInTheDocument();
    expect(screen.getByText('Pre-trip check (1 of 4 done)')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Add your first truck' })).toHaveAttribute('href', '/fleet');
    expect(screen.getByRole('link', { name: 'Create a trip' })).toHaveAttribute('href', '/trips/new');
  });

  test('home shows trips on the road, late trips and papers to renew', async () => {
    const line = { ...saved, status: 'in_progress', driver: 'Asha Test', vehicle: 'KDA 123A', is_late: false };
    axios.get.mockResolvedValue({ data: {
      ...quietDay,
      on_road: [{ ...line, duty: { status: 'driving', since: '2026-02-05T09:00:00Z', driving_left_minutes: 150 }, last_seen: { lat: -0.54, lng: 37.45, place: 'Embu', at: '2026-02-05T09:00:00Z' } }],
      starting_soon: [{ ...line, id: 4, is_late: true }],
      papers: [{ name: 'KDA 123A', document: 'insurance', page: 'fleet', expiry: { date: '2026-01-10', status: 'expired' } }],
      yard: [
        { id: 5, registration_number: 'KDA 123A', name: 'Scania R450', trip_id: 3, expired: [] },
        { id: 6, registration_number: 'KDB 1', name: 'Volvo FH', trip_id: null, expired: ['insurance'] },
        { id: 7, registration_number: 'KDC 1', name: 'Volvo FH', trip_id: null, expired: [] },
      ],
      counts: { on_road: 1, starting_soon: 60, papers: 1, late: 4, ready: 1, trucks: 3 },
      setup: { truck: true, driver: true, client: true, trip: true },
      business: {
        weeks: [{ start: '2026-01-26', trips: 3 }, { start: '2026-02-02', trips: 5 }],
        distance: { value: 1610, unit: 'km' }, fuel: { value: 300, unit: 'litres' },
        fuel_costs: [{ currency: 'KES', this_month: '150.00', before: '70.00' }],
      },
    } });
    openAs('owner', ADMIN_HOME);
    await waitFor(() => expect(onMap('trucks')[0]?.geometry.coordinates).toEqual([37.45, -0.54]));
    expect(screen.getByRole('link', { name: 'KDA 123A' })).toHaveAttribute('href', '/fleet');
    expect(screen.getByText(/Driving since .* 2h 30m of driving left/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /KDA 123A.*On the road/ })).toHaveAttribute('href', '/trips/3');
    expect(screen.getByRole('link', { name: /KDB 1.*Expired: insurance/ })).toHaveAttribute('href', '/fleet');
    expect(screen.getByRole('link', { name: /KDC 1.*Ready/ })).toBeInTheDocument();
    expect(screen.getByText('1,610 km')).toBeInTheDocument();
    expect(screen.getByText(/30 days before: KES\s70/)).toBeInTheDocument();
    expect(screen.queryByText(/Pre-trip check/)).toBeNull(); // nothing left to set up
    expect(screen.getByRole('link', { name: /Not started yet/ })).toHaveAttribute('href', '/trips/4');
    expect(screen.getByText('Showing the first 1 of 60.')).toBeInTheDocument();
  });

  test('fleet shows expired papers and edits a truck', async () => {
    axios.patch.mockResolvedValue({ data: truck });
    openAs('dispatcher', '/fleet');
    expect(await screen.findByText('Expired')).toBeInTheDocument();
    clickButton('Edit KDA 123A');
    type('Insurance expires', '2031-05-01');
    clickButton('Save');
    expect(await screen.findByText('Saved.')).toBeInTheDocument();
    const [url, details] = sent('patch');
    expect(url).toBe(`${API}/vehicles/5/`);
    expect(details).toMatchObject({ registration_number: 'KDA 123A', insurance_expiry: '2031-05-01', year: null, inspection_expiry: null });
  });

  test('a truck can be checked with the official register, and its date used', async () => {
    const dutch = { ...truck, registration_number: '12-ABC-3', can_check: true, last_check: null };
    const last_check = {
      register: 'RDW, Netherlands', checked_at: '2026-02-05T09:00:00Z', found: true, truck: 'SCANIA S650', insured: false,
      exported: null, inspection_expiry: '2027-05-17', tachograph_expiry: null,
      expiries: { inspection_expiry: { date: '2027-05-17', status: 'valid' }, tachograph_expiry: null },
    };
    let trucks = [dutch, truck]; // the second is Kenyan and has no register yet
    axios.get.mockImplementation((url) => Promise.resolve({ data: url.endsWith('/countries/') ? [] : trucks }));
    openAs('dispatcher', '/fleet');
    const button = await screen.findByRole('button', { name: /^Check official record/ });

    axios.post.mockRejectedValueOnce({ response: { status: 503, data: { detail: 'The register is busy.' } } });
    fireEvent.click(button);
    expect(await screen.findByText('The register is busy.')).toBeInTheDocument();

    axios.post.mockImplementation(() => { trucks = [{ ...dutch, last_check }, truck]; return Promise.resolve({}); });
    fireEvent.click(button);
    expect(await screen.findByText('SCANIA S650')).toBeInTheDocument();
    expect(sent('post')[0]).toBe(`${API}/vehicles/5/check/`);
    expect(axios.patch).not.toHaveBeenCalled(); // people decide

    axios.patch.mockImplementation(() => { trucks = [{ ...dutch, last_check, inspection_expiry: '2027-05-17' }]; return Promise.resolve({}); });
    clickButton('Use this date');
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Use this date' })).toBeNull());
    expect(sent('patch')).toEqual([`${API}/vehicles/5/`, { inspection_expiry: '2027-05-17' }]);
  });

  test('adding a truck shows why Django refused it, and keeps what was typed', async () => {
    axios.post.mockRejectedValue({ response: { status: 400, data: { registration_number: ['You already have a truck with this number.'] } } });
    openAs('owner', '/fleet');
    fireEvent.click(await screen.findByRole('button', { name: 'Add a truck' }));
    type('Registration number', 'KDA 123A');
    type('Registered in', 'KE');
    type('Make', 'MAN');
    type('Model', 'TGX');
    type('Type', 'rigid');
    clickButton('Save');
    expect(await screen.findByText('You already have a truck with this number.')).toBeInTheDocument();
    expect(screen.getByLabelText('Make')).toHaveValue('MAN');
    expect(sent('post')[1]).toMatchObject({ registration_country: 'KE', vehicle_type: 'rigid', year: null });
  });

  test('adds a client', async () => {
    axios.post.mockResolvedValue({ data: client });
    openAs('owner', '/clients');
    fireEvent.click(await screen.findByRole('button', { name: 'Add a client' }));
    type('Company', 'Tea Exports');
    clickButton('Save');
    expect(await screen.findByText('Saved.')).toBeInTheDocument();
    expect(sent('post')).toEqual([`${API}/clients/`, { company_name: 'Tea Exports', contact_person: '', phone: '', email: '', free_waiting_minutes: 120, waiting_rate: null, waiting_currency: '', fuel_base: null, fuel_currency: '', fuel_share: null, fuel_limit: 5 }]);
  });

  test('drivers can be edited but not added, and accounts without a profile are named', async () => {
    openAs('owner', '/drivers');
    expect(await screen.findByText(/save their profile: newbie/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Add/ })).toBeNull();
    expect(screen.getByText('No, access removed')).toBeInTheDocument();
    clickButton('Edit Asha Test');
    expect(screen.getByLabelText('Licence expires')).toBeInTheDocument();
    expect(screen.queryByLabelText('Email')).toBeNull();
  });

  test('long lists can be searched', async () => {
    axios.get.mockImplementation((url) => Promise.resolve({
      data: url.endsWith('/countries/') ? [] : ['A1', 'A2', 'A3', 'A4', 'A5', 'B6'].map((name, id) => ({ ...truck, id, registration_number: name })),
    }));
    openAs('owner', '/fleet');
    type(await screen.findByLabelText('Search') && 'Search', 'b');
    expect(screen.getAllByRole('button', { name: /^Edit/ })).toHaveLength(1);
  });

  test('trips can be paged and filtered', async () => {
    openAs('dispatcher', '/trips');
    expect(await screen.findByRole('link', { name: /Juja to Embu/ })).toHaveTextContent('Driver Asha Test');
    clickButton('Next page');
    expect(await screen.findByText('There are no trips here yet.')).toBeInTheDocument();
    clickButton('Completed and cancelled');
    await waitFor(() => expect(axios.get).toHaveBeenLastCalledWith(`${API}/trips/?show=closed&page=1`, expect.anything()));
  });

  test('creates a trip', async () => {
    axios.post.mockResolvedValue({ data: { id: 3 } });
    openAs('dispatcher', '/trips/new');
    await screen.findByLabelText('Pickup town');
    expect(within(screen.getByLabelText('Driver')).queryByText('Old Hand')).toBeNull();
    await chooseTown('Pickup town', 'Juj', 'Juja, Kiambu, Kenya');
    type('Drop-off town', 'Emb'); // typed, but not chosen yet
    type('Pickup time', '2030-01-01T09:00');
    type('Drop-off time', '2030-01-01T17:00');
    type('Driver', '1');
    type('Truck', '5');
    type('Distance (km)', '350.5');
    clickButton('Add cargo');
    type('What is it?', 'Tea chests');
    clickButton('Save trip');
    expect(axios.post).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole('button', { name: 'Embu, Embu County, Kenya' }));
    clickButton('Save trip');
    await expectPath('/trips/3');
    expect(sent('post')).toEqual([`${API}/trips/`, {
      status: 'planned', ask_driver: true, pickup_town: 12, drop_off_town: 11, driver: 1, co_driver: null, vehicle: 5, client: null,
      pickup_time: new Date('2030-01-01T09:00').toISOString(), drop_off_time: new Date('2030-01-01T17:00').toISOString(),
      distance: '350.5', cargo: [{ description: 'Tea chests', quantity: 1, weight_kg: null, notes: '' }],
    }]);
  });

  test('editing keeps the towns and times that were not touched', async () => {
    axios.patch.mockResolvedValue({ data: { id: 3 } });
    openAs('owner', '/trips/3/edit');
    expect(await screen.findByText('Now: Juja. Leave empty to keep it.')).toBeInTheDocument();
    type('Pickup town', 'Emb');
    type('Pickup town', ''); // changed their mind
    type('Status', 'in_progress');
    clickButton('Remove item 1');
    clickButton('Save trip');
    await expectPath('/trips/3');
    const [url, details] = sent('patch');
    expect(url).toBe(`${API}/trips/3/`);
    expect(details).toMatchObject({ status: 'in_progress', driver: 1, vehicle: 5, distance: 772.5, cargo: [] });
    expect(details.pickup_town).toBeUndefined();
    expect(new Date(details.pickup_time)).toEqual(new Date(saved.pickup_time));
  });
});

describe('trip steps', () => {
  const API = 'http://localhost:8000/api/trips/3/steps/';
  const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const arrived = { kind: 'arrived_drop_off', happened_at: '2026-02-05T09:00:00Z', place: 'Embu', lat: -0.54, lng: 37.45, by: 'Asha Test', receiver_name: '', signature: [] };
  const stop = {
    stop: 'drop_off', arrived_at: arrived.happened_at, planned_at: '2026-02-05T08:30:00Z', counts_from: arrived.happened_at, late_minutes: 30,
    ended_at: null, is_running: true, free_minutes: 120, waited_minutes: 200, over_minutes: 80,
  };
  const waiting = { now: '2026-02-05T12:20:00Z', company: 'Asha Haulage', left: ['delivered'], steps: [arrived], stops: [stop] };
  const signed = { ...arrived, kind: 'delivered', happened_at: '2026-02-05T12:20:00Z', receiver_name: 'Mary Gate', signature: [[[1, 2], [30, 40]]] };
  const delivered = { ...waiting, left: [], steps: [arrived, signed], stops: [{ ...stop, is_running: false, ended_at: signed.happened_at }] };
  const open = (role, steps, path = '/trips/3') => {
    giveTrip(bareTrip);
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.endsWith('/steps/') ? Promise.resolve({ data: steps() }) : others(url)));
    openAs(role, path);
  };
  beforeEach(() => { axios.post.mockReset(); axios.patch.mockReset(); });

  test('the driver presses the next step', async () => {
    let now = { ...waiting, left: ['arrived_pickup', 'loaded', 'left_pickup'], steps: [], stops: [] };
    open('driver', () => now);
    axios.post.mockImplementation(() => { now = { ...now, left: ['loaded', 'left_pickup'], steps: [{ ...arrived, kind: 'arrived_pickup' }] }; return Promise.resolve({ data: now }); });
    fireEvent.click(await screen.findByRole('button', { name: 'Arrived at pickup' }));
    expect(await screen.findByText('Saved: arrived at pickup.')).toBeInTheDocument();
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual([API, { kind: 'arrived_pickup' }]);
    expect(screen.getByRole('button', { name: 'Loaded' })).toHaveClass('next-step');
  });

  test('the clock shows what is over, and delivery needs a name and a signature', async () => {
    open('driver', () => waiting);
    expect(await screen.findByText('3h 20m')).toBeInTheDocument();
    expect(screen.getByText('1h 20m over the free time')).toBeInTheDocument();
    clickButton('Delivered');
    type('Who received the cargo?', 'Mary Gate');
    clickButton('Save delivery');
    expect(await screen.findByText(/Please ask them to sign/)).toBeInTheDocument();
    expect(axios.post).not.toHaveBeenCalled();

    axios.post.mockRejectedValueOnce({ response: { status: 400, data: { detail: 'This trip is closed.' } } });
    fireEvent.click(screen.getByLabelText('They could not sign'));
    clickButton('Save delivery');
    expect(await screen.findByText('This trip is closed.')).toBeInTheDocument();
    expect(axios.post.mock.calls[0][1]).toEqual({ kind: 'delivered', receiver_name: 'Mary Gate', could_not_sign: true });
    expect(screen.getByLabelText('Who received the cargo?')).toHaveValue('Mary Gate'); // nothing typed is lost
  });

  test('the office closes a delivered trip and opens the report', async () => {
    open('dispatcher', () => delivered);
    axios.patch.mockResolvedValue({ data: {} });
    fireEvent.click(await screen.findByRole('button', { name: 'Mark as completed' }));
    expect(await screen.findByText('This trip is completed.')).toBeInTheDocument();
    expect(axios.patch.mock.calls[0].slice(0, 2)).toEqual(['http://localhost:8000/api/office/trips/3/', { status: 'completed' }]);
    clickLink('Waiting-time report');
    await expectPath('/trips/3/report');
    expect(await screen.findByRole('img', { name: 'Signature of Mary Gate' })).toBeInTheDocument();
    expect(screen.getByText('3h 20m, 1h 20m over the free time')).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Arrived at drop-off.*Near Embu \(-0.5400, 37.4500\).*Asha Test/ })).toBeInTheDocument();
  });

  test('a missed step says so', async () => {
    open('owner', () => ({ ...delivered, stops: [{ ...stop, is_running: false, waited_minutes: null, over_minutes: null }] }), '/trips/3/report');
    expect(await screen.findByText('Not known, because a step was missed')).toBeInTheDocument();
  });
});

describe('SOS', () => {
  const API = 'http://localhost:8000/api';
  const cab = {
    now: '2026-02-05T10:00:00Z', is_demo: false, office_phone: '+254 711 000 111', name: 'Asha Test', truck: 'KDA 123A', checked: '2026-12-25', sources: [], alert: null,
    kinds: [['danger', 'In danger, or being robbed'], ['breakdown', 'Breakdown']],
    numbers: [{ code: 'KE', country: 'Kenya', police: '999', ambulance: '999' }, { code: 'UG', country: 'Uganda', police: '999', ambulance: null }, { code: 'SS', country: 'South Sudan', police: null, ambulance: null }],
  };
  const sent = { id: 4, kind: '', note: '', raised_at: '2026-02-05T09:59:00Z', safe_at: null, taken_by: null, taken_at: null, place: 'Voi', located_at: '2026-02-05T09:59:00Z' };
  let answer;
  const open = (role, data) => {
    answer = data;
    axios.post.mockReset();
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.endsWith('/sos/') ? Promise.resolve({ data: answer }) : others(url)));
    openAs(role, '/sos');
  };
  afterEach(() => { jest.useRealTimers(); });

  test('the numbers to call come first, and what is not confirmed is said', async () => {
    open('driver', cab);
    expect((await screen.findAllByRole('link', { name: /999/ })).map((link) => link.getAttribute('href'))).toEqual(['tel:999', 'tel:999']);
    expect(screen.getByText(/could not confirm the number for an ambulance/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /112/ })).toHaveAttribute('href', 'tel:112');
    expect(screen.getByRole('link', { name: 'Call your office' })).toHaveAttribute('href', 'tel:+254711000111');
    expect(decodeURIComponent(screen.getByRole('link', { name: 'Text your office' }).getAttribute('href'))).toContain('SOS. I need help. This is Asha Test, truck KDA 123A.');
  });

  test('a short tap asks first, and holding sends it', async () => {
    open('driver', cab);
    const button = await screen.findByRole('button', { name: /SOS/ });
    fireEvent.pointerDown(button);
    fireEvent.pointerUp(button);
    expect(axios.post).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Send the alert now' })).toBeInTheDocument();
    clickButton('Cancel');
    axios.post.mockResolvedValue({ data: {} });
    jest.useFakeTimers();
    answer = { ...cab, alert: sent };
    fireEvent.pointerDown(button);
    await act(async () => { jest.advanceTimersByTime(1600); });
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual([`${API}/sos/`, expect.objectContaining({ phone_key: expect.any(String) })]);
    expect(screen.getByText(/Nobody has answered yet/)).toBeInTheDocument();
  });

  test('without a signal it says that nobody knows, and goes before everything else', async () => {
    open('driver', cab);
    axios.post.mockRejectedValue(new Error('Network Error'));
    localStorage.setItem('outbox', JSON.stringify([{ id: 'old', user: 'asha', type: 'fuel', tripId: 3, at: Date.now(), data: { volume: 1, odometer: 2 } }]));
    fireEvent.click(await screen.findByRole('button', { name: /^SOS/ }));
    clickButton('Send the alert now');
    expect(await screen.findByText(/your office does not know yet/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'SOS, not sent yet' })).toBeInTheDocument();
    expect(axios.post.mock.calls.some(([url]) => url === `${API}/sos/`)).toBe(true); // although the fuel is still waiting
    expect(screen.getByText(/1 record is kept/)).toBeInTheDocument();
    clickButton('I do not need help any more');
    expect(await screen.findByRole('button', { name: /^SOS/ })).toBeInTheDocument();
  });

  test('the driver sees who helps, and is told not to wait for nobody', async () => {
    open('driver', { ...cab, alert: { ...sent, raised_at: '2026-02-05T09:50:00Z' } });
    expect(await screen.findByText(/Do not wait for the office/)).toBeInTheDocument();
    axios.post.mockResolvedValue({ data: {} });
    answer = { ...cab, alert: { ...sent, taken_by: 'Grace', taken_at: '2026-02-05T10:00:00Z', kind: 'danger' } };
    clickButton('In danger, or being robbed');
    expect(await screen.findByText(/Grace is helping you/)).toBeInTheDocument();
    expect(axios.post).toHaveBeenCalledWith(`${API}/sos/4/`, { kind: 'danger' }, expect.anything());
  });

  const call = {
    id: 4, name: 'Asha Test', phone: '+254700', kind: 'Accident', note: '', raised_at: '2026-02-05T09:55:00Z', sent_at: null, safe_at: null, taken_at: null, taken_by: null,
    partner: null, trip: 3, truck: 'KDA 123A', cargo: ['Tea'], where: { lat: -3.39, lng: 38.57, place: 'Voi', at: '2026-02-05T09:55:00Z', is_from_alert: true },
    numbers: cab.numbers, words: 'A truck driver needs help.',
  };
  const desk = { now: '2026-02-05T10:00:00Z', phone: '', open: [call], past: [] };

  test('the office answers it, and can only close it with how it ended', async () => {
    open('dispatcher', desk);
    expect(await screen.findByText('SOS: Asha Test needs help')).toBeInTheDocument();
    expect(screen.getByText('Pressed 5 min ago')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Close this alert' })).toBeDisabled();
    axios.post.mockResolvedValue({ data: {} });
    answer = { ...desk, open: [{ ...call, taken_by: 'Grace', safe_at: '2026-02-05T09:58:00Z' }] };
    clickButton('I will help');
    expect(await screen.findByText('SOS: Asha Test is being helped by Grace')).toBeInTheDocument();
    expect(axios.post).toHaveBeenCalledWith(`${API}/office/sos/4/`, { action: 'take' }, expect.anything());
    expect(screen.getByText(/Someone could have forced them/)).toBeInTheDocument();
    answer = { ...desk, open: [] };
    fireEvent.change(screen.getByLabelText(/how did it end/), { target: { value: 'Towed' } });
    clickButton('Close this alert');
    expect(await screen.findByText('Nobody needs help right now.')).toBeInTheDocument();
    expect(axios.post).toHaveBeenLastCalledWith(`${API}/office/sos/4/`, { action: 'close', outcome: 'Towed' }, expect.anything());
  });

  test('the alarm is on every office page', async () => {
    open('owner', desk);
    fireEvent.click(await screen.findByRole('button', { name: 'Trucks' }));
    clickLink('Fleet');
    await expectPath('/fleet');
    expect(screen.getByRole('link', { name: 'Answer now' })).toHaveAttribute('href', '/sos');
  });
});

describe('return loads', () => {
  const km = (value) => ({ value, unit: 'km' });
  const option = {
    kind: 'request', id: 7, name: 'Sisal Ltd', pickup: 'Mombasa', drop_off: 'Nairobi', start: '2026-02-01T08:00:00Z', arrival: '2026-02-01T20:00:00Z', weight_kg: 9000,
    saved: km(480), loaded: km(485), empty: km(5), check: ['Ben has another trip in between.'], link: '/trips/new?request=7&driver=2&truck=5&at=20260201T0800&to=20260201T2000',
  };
  const leg = { trip: 3, truck: 'KBB 2', driver: 'Ben Test', place: 'Mombasa', goal: 'Nairobi', free_at: '2026-01-31T08:00:00Z', is_there: false, next_trip: null, empty: km(485), missed: [{ name: 'Tea, Voi to Nairobi', why: 'KBB 2 can only carry 28,000 kg' }], options: [option], clients: [] };
  const quiet = { ...leg, trip: 4, truck: 'KAA 1', options: [], missed: [], clients: [{ name: 'Tea Exports', loads: 3, contact: { name: 'Amina', phone: '+254 700', email: 'tea@example.com' }, message: 'Do you have a load?' }] };
  const open = (legs) => {
    axios.get.mockImplementation((url) => Promise.resolve({ data: url.endsWith('/office/returns/') ? { legs, empty: km(970) } : {} }));
    openAs('dispatcher', '/returns');
  };

  test('the office sees what each empty truck could carry, and what was ruled out', async () => {
    open([leg, quiet]);
    expect(await screen.findByText('Saves 480 km of empty driving')).toBeInTheDocument();
    expect(screen.getByText('970 km')).toBeInTheDocument();
    expect(screen.getByText('Ben has another trip in between.')).toBeInTheDocument();
    expect(screen.getByText(/can only carry 28,000 kg/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Plan this trip' })).toHaveAttribute('href', option.link);
    expect(screen.getByText('Comes back empty')).toBeInTheDocument();
    expect(screen.getByText('Do you have a load?')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open in WhatsApp' }).href).toContain('wa.me/254700');
  });

  test('nothing to fill is said plainly', async () => {
    open([]);
    expect(await screen.findByText(/No truck has a long empty drive coming up/)).toBeInTheDocument();
  });
});

describe('stop scorecards', () => {
  const none = { yes: 0, total: 0 };
  const site = {
    client: { id: 1, name: 'Coast Cement' }, stop: 'drop_off', place: 'Mombasa', visits: 5, known: 4, level: 'slow', usual_minutes: 330, worst_minutes: 400,
    over_visits: 4, lost_minutes: 600, free_minutes: 180, late_visits: 1, last_visit: '2026-02-01T08:00:00Z', has_rate: true, worth: { amount: '25000.00', currency: 'KES' },
    answers: { is_safe: { yes: 4, total: 5 }, has_parking: none, has_toilet: { yes: 0, total: 5 }, is_respectful: none },
    notes: [{ note: 'Use gate B', rated_at: '2026-02-01T08:00:00Z' }],
  };
  const quick = { ...site, client: { id: 2, name: 'Tea Exports' }, stop: 'pickup', place: 'Embu', level: 'new', known: 1, usual_minutes: 20, lost_minutes: 0, over_visits: 0, worth: null, notes: [] };

  test('the office sees the slowest first, with facts and what it is worth', async () => {
    axios.get.mockImplementation((url) => Promise.resolve({ data: url.endsWith('/office/sites/') ? { sites: [site, quick], total: 2, enough: 3, lost_minutes: 600, visits: 10 } : {} }));
    openAs('owner', '/sites');
    expect(await screen.findByRole('heading', { name: 'Coast Cement' })).toBeInTheDocument();
    expect(screen.getByText(/Trucks usually wait 5h 30m/)).toBeInTheDocument();
    expect(screen.getByText('4 of 4 timed visits')).toBeInTheDocument();
    expect(screen.getByText(/That time is worth/)).toHaveTextContent(/25,000/);
    expect(screen.getAllByText('Toilet for drivers')[0].closest('li')).toHaveTextContent('0 of 5');
    expect(screen.getByText('Use gate B')).toBeInTheDocument();
    expect(screen.getByText('Too few visits to say')).toBeInTheDocument(); // one visit proves nothing
    clickButton('Only slow ones');
    expect(screen.queryByRole('heading', { name: 'Tea Exports' })).toBeNull();
    fireEvent.change(screen.getByLabelText('Find a client or town'), { target: { value: 'embu' } });
    expect(screen.getByText('No site matches.')).toBeInTheDocument();
  });

  const openTrip = (stops, more = {}) => {
    axios.post.mockReset();
    giveTrip(bareTrip);
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.endsWith('/3/sites/') ? Promise.resolve({ data: { has_client: true, can_rate: true, stops, ...more } }) : others(url)));
    openAs('driver', '/trips/3');
  };
  const pickup = { stop: 'pickup', place: 'Embu', has_arrived: true, site: null, mine: null };
  const dropOff = { stop: 'drop_off', place: 'Mombasa', has_arrived: false, site, mine: null };

  test('a driver knows what to expect, and answers only where they have been', async () => {
    openTrip([pickup, dropOff]);
    expect(await screen.findByText(/Trucks usually wait 5h 30m/)).toBeInTheDocument();
    expect(screen.getByText(/No truck of your company has recorded a visit here/)).toBeInTheDocument();
    expect(screen.getAllByRole('group', { name: 'Did you feel safe?' })).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
    fireEvent.click(within(screen.getByRole('group', { name: 'Did you feel safe?' })).getByRole('button', { name: 'No' }));
    fireEvent.change(screen.getByLabelText(/A tip for the next driver/), { target: { value: ' No lights ' } });
    axios.post.mockResolvedValue({ data: {} });
    clickButton('Save');
    expect(await screen.findByText('Thank you. The next driver will know.')).toBeInTheDocument();
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual(['http://localhost:8000/api/trips/3/sites/', expect.objectContaining({ stop: 'pickup', is_safe: false, has_toilet: null, note: 'No lights' })]);
  });

  test('answers wait for a signal, and can be changed', async () => {
    openTrip([{ ...pickup, mine: { is_safe: true, has_parking: null, has_toilet: null, is_respectful: null, note: '' } }]);
    fireEvent.click(await screen.findByRole('button', { name: 'Change my answers' }));
    expect(within(screen.getByRole('group', { name: 'Did you feel safe?' })).getByRole('button', { name: 'Yes' })).toHaveAttribute('aria-pressed', 'true');
    axios.post.mockRejectedValue(new Error('Network Error'));
    clickButton('Save');
    expect(await screen.findByText(/kept on your phone and sent later/)).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem('outbox'))[0]).toMatchObject({ type: 'rating', tripId: 3, data: { stop: 'pickup', is_safe: true } });
  });
});

describe('trip offers', () => {
  const offer = {
    id: 5, status: 'open', reason: '', reason_name: '', note: '', is_current: true, is_changed: false, is_safety: false, late_minutes: 0,
    asked_at: '2026-02-04T08:00:00Z', answer_by: '2026-02-04T20:00:00Z', answered_at: null, sent_at: null, driver: { id: 1, name: 'Asha Test' },
    trip: 3, pickup: 'Embu', drop_off: 'Voi', pickup_time: '2026-02-05T06:00:00Z', drop_off_time: '2026-02-05T18:00:00Z', truck: 'KDA 1', partner: null,
    cargo: [{ description: 'Tea', quantity: 40, weight_kg: 9000 }], distance: { value: 400, unit: 'km' },
    clash: '', arrival: '2026-02-05T15:00:00Z', has_rules: true, is_team: false,
  };
  const reasons = [['rest', 'I need rest, or my hours do not fit'], ['truck', 'The truck is not safe or not ready']];
  const openCab = (...offers) => {
    axios.post.mockReset();
    axios.get.mockImplementation((url) => Promise.resolve({ data: url.endsWith('/api/offers/') ? { offers, reasons } : url.endsWith('/cab/') ? quietCab : {} }));
    openAs('driver', DRIVER_HOME);
  };

  test('a driver sees the trip and whether it fits before saying yes', async () => {
    openCab(offer);
    expect(await screen.findByRole('heading', { name: 'Can you take this trip?' })).toBeInTheDocument();
    expect(screen.getByText('Embu to Voi')).toBeInTheDocument();
    expect(screen.getByText('40 x Tea, 9,000 kg')).toBeInTheDocument();
    expect(screen.getByText('This fits your hours.')).toBeInTheDocument();
    axios.post.mockResolvedValue({ data: {} });
    axios.get.mockImplementation((url) => Promise.resolve({ data: url.endsWith('/cab/') ? quietCab : { offers: [], reasons } }));
    clickButton('Accept the trip');
    await waitFor(() => expect(screen.queryByRole('heading', { name: 'Can you take this trip?' })).toBeNull());
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual(['http://localhost:8000/api/trips/3/offer/', expect.objectContaining({ offer: 5, answer: 'accept' })]);
  });

  test('saying no needs a reason, and waits for a signal', async () => {
    openCab({ ...offer, late_minutes: 180 });
    expect(await screen.findByText('The times do not fit your hours.')).toBeInTheDocument();
    clickButton('Say no');
    fireEvent.change(screen.getByLabelText(/Anything to add/), { target: { value: ' Brakes ' } });
    axios.post.mockRejectedValue(new Error('Network Error'));
    clickButton('The truck is not safe or not ready');
    expect(await screen.findByText(/You said no. Your phone has no signal/)).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem('outbox'))[0]).toMatchObject({ type: 'offer', tripId: 3, data: { offer: 5, answer: 'decline', reason: 'truck', note: 'Brakes' } });
  });

  test.each([
    [{ clash: 'is on trip 9 then' }, /clashes with another trip/], [{ is_team: true, partner: 'Ben Test', arrival: null }, /share the driving with Ben Test/],
    [{ truck: null, arrival: null }, /No truck is chosen yet/], [{ has_rules: false }, /Check your hours yourself/],
    [{ is_changed: true }, /so you are asked again/], [{ status: 'declined', reason_name: 'A personal reason' }, /you can still accept/],
  ])('says it plainly for %j', async (changes, words) => {
    openCab({ ...offer, ...changes });
    expect(await screen.findByText(words)).toBeInTheDocument();
  });

  test('the office sees a safety reason and can offer it to someone else', async () => {
    const said = { ...offer, status: 'declined', reason: 'truck', reason_name: 'The truck is not safe or not ready', is_safety: true, answered_at: '2026-02-04T09:00:00Z', late_minutes: 0 };
    axios.post.mockReset();
    axios.get.mockImplementation((url) => Promise.resolve({ data: url.endsWith('/3/offer/') ? { offers: [said], reasons, is_planned: true, match: { trip: 3, start: offer.pickup_time, end: offer.drop_off_time, weight: 9000 } }
      : url.includes('/office/match/') ? { has_trucks: true, has_drivers: true, left_out: [], options: [{ truck: { id: 2, name: 'KDB 2', model: 'MAN' }, driver: { id: 12, name: 'Ben Test' }, arrival: offer.arrival, late_start_minutes: 0, late_minutes: 0, good: [], check: [] }] }
        : url.endsWith('/trips/3/') ? { ...bareTrip, status: 'planned' } : url.endsWith('/duty/') ? noLog : url.endsWith('/fuel/') ? noFuel : {} }));
    openAs('dispatcher', '/trips/3');
    expect(await screen.findByText(/For safety: The truck is not safe or not ready/)).toBeInTheDocument();
    expect(screen.getByText(/Fix the safety problem before you ask someone else/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ask again' })).toBeNull(); // not as easy as that
    clickButton('Offer it to someone else');
    axios.post.mockResolvedValue({ data: {} });
    fireEvent.click(await screen.findByRole('button', { name: 'Offer it to Ben Test, with KDB 2' }));
    await waitFor(() => expect(axios.post.mock.calls[0]?.slice(0, 2)).toEqual(['http://localhost:8000/api/office/trips/3/ask/', { driver: 12, vehicle: 2 }]));
  });
});

describe('the load matcher', () => {
  const request = {
    id: 7, status: 'open', company_name: 'Tea Exports', contact_person: 'Mary', phone: '', email: 'mary@example.com', client: null,
    pickup: { id: 1, name: 'Embu' }, drop_off: { id: 2, name: 'Voi' }, pickup_date: '2099-02-05', drop_off_date: null,
    cargo: 'Tea', quantity: 40, weight_kg: 9000, notes: '',
  };
  const option = (id, more = {}) => ({
    truck: { id, name: `KDA ${id}`, model: 'Scania R450' }, driver: { id: id + 10, name: `Driver ${id}` }, empty: { value: 12, unit: 'km' },
    arrival: '2099-02-05T15:20:00Z', late_start_minutes: 0, late_minutes: 0, good: [`KDA ${id} drives 12 km empty to the pickup`], check: [], ...more,
  });
  const answer = {
    options: [option(1), option(2, { late_minutes: 90, check: ['We do not know where Driver 2 is.'] })],
    left_out: [{ name: 'KDA 3', why: 'is on trip 9 then' }], has_trucks: true, has_drivers: true, distance: { value: 400, unit: 'km' },
  };
  const records = {
    vehicles: [1, 2].map((id) => ({ id, registration_number: `KDA ${id}`, make: 'Scania', model: 'R450' })), clients: [],
    drivers: { drivers: [11, 12].map((id) => ({ id, name: `Driver ${id - 10}`, can_drive: true })), without_profile: [] },
  };
  const open = (path, match = () => Promise.resolve({ data: answer })) => {
    const asked = [];
    axios.get.mockImplementation((url) => {
      if (url.includes('/office/match/')) { asked.push(Object.fromEntries(new URL(url).searchParams)); return match(); }
      const kind = Object.keys(records).find((name) => url.endsWith(`/office/${name}/`));
      if (kind) return Promise.resolve({ data: records[kind] });
      if (url.includes('/requests/7/')) return Promise.resolve({ data: request });
      if (url.includes('/office/units/')) return Promise.resolve({ data: { distance: 'km' } });
      return Promise.resolve({ data: {} });
    });
    openAs('dispatcher', path);
    return asked;
  };

  test('a client request is matched at once, and choosing fills in the form', async () => {
    const asked = open('/trips/new?request=7');
    fireEvent.click(await screen.findByRole('button', { name: 'Choose KDA 1 and Driver 1' }));
    expect(asked).toHaveLength(1);
    expect(asked[0]).toMatchObject({ pickup: '1', drop_off: '2', weight: '9000' });
    expect(screen.getByLabelText('Truck')).toHaveValue('1');
    expect(screen.getByLabelText('Driver')).toHaveValue('11');
    expect(screen.getByLabelText('Drop-off time').value).toMatch(/^2099-02-05T/); // it was empty
    expect(screen.getByRole('button', { name: 'Chosen' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('Best match')).toBeInTheDocument();
    expect(screen.getByText(/1h 30m after the planned drop-off/)).toBeInTheDocument();
    expect(screen.getByText('We do not know where Driver 2 is.')).toBeInTheDocument();
    expect(screen.getByText(/is on trip 9 then/)).toBeInTheDocument();
    expect(axios.post).not.toHaveBeenCalled(); // the office still has to save
  });

  test('old answers are hidden once the trip changes', async () => {
    open('/trips/new?request=7');
    await screen.findByRole('button', { name: 'Choose KDA 1 and Driver 1' });
    fireEvent.change(screen.getByLabelText('Pickup time'), { target: { value: '2099-03-01T08:00' } });
    expect(await screen.findByText('You changed the trip, so look again.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Choose KDA/ })).toBeNull();
  });

  test('waits for the towns, and says when nobody can go', async () => {
    const asked = open('/trips/new');
    expect(await screen.findByRole('button', { name: 'Find the best truck and driver' })).toBeDisabled();
    expect(asked).toHaveLength(0);
    cleanup();
    open('/trips/new?request=7', () => Promise.resolve({ data: { ...answer, options: [], has_drivers: false } }));
    expect(await screen.findByText(/^No driver can take this load then/)).toBeInTheDocument();
  });
});

describe('the road on the map', () => {
  const road = {
    points: [[-1.1, 37.02], [-0.9, 37.1], [-0.7, 37.3], [-0.57, 37.5]], done: 1, has_ferry: false,
    distance: { value: 1195, unit: 'km' }, left: { value: 1000, unit: 'km' },
  };
  const stop = (id, kind, at, more = {}) => ({ id, kind, name: `${kind} ${id}`, lat: -0.9, lng: 37.1, at, off: 0.2, trucks: false, always_open: false, toilets: false, shower: false, ...more });
  const places = { unit: 'km', stops: [stop(1, 'fuel', 100), stop(2, 'fuel', 203, { trucks: true }), stop(3, 'rest', 240, { toilets: true }), stop(4, 'fuel', 700)] };
  const parts = () => onMap('roads').map(({ geometry, properties }) => [properties.part, geometry.coordinates.length]);
  const open = (answer, { role = 'driver', path = '/trips/3', stops = places, more = () => null } = {}) => {
    giveTrip(bareTrip);
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.endsWith('/route/') ? answer()
      : url.endsWith('/3/stops/') ? Promise.resolve({ data: stops }) : more(url) || others(url)));
    openAs(role, path);
  };
  beforeEach(() => { mockMaps.length = 0; });
  afterEach(() => { delete navigator.vibrate; Object.defineProperty(navigator, 'geolocation', { value: undefined, configurable: true }); });

  test('shows the way by road, the part behind the truck and the stops', async () => {
    open(() => Promise.resolve({ data: road }), { role: 'dispatcher' });
    await waitFor(() => expect(parts()).toEqual([['ahead', 3], ['done', 2]]));
    await waitFor(() => expect(onMap('stops')).toHaveLength(4));
    expect(onMap('trucks')).toHaveLength(1);
    expect(screen.getByText('1,195 km').closest('li')).toHaveTextContent('1,195 km by road, about 1,000 km left');
    expect(theMap().calls.some(([name]) => name === 'fitBounds')).toBe(true);
  });

  test('says how far the next fuel and rest are, and warns before a long gap', async () => {
    open(() => Promise.resolve({ data: road }), { role: 'dispatcher' });
    expect(await screen.findByText(/Fill up at fuel 2. After it we know no fuel for 497 km/)).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /8.0 km fuel 2/ })).toHaveLength(2);
    expect(screen.queryByRole('alert')).toBeNull(); // the last record is too old to say it is close
    expect(screen.getAllByRole('button', { name: /45 km rest 3/ })).toHaveLength(2); // the nearest, and in the full list
    fireEvent.click(screen.getAllByRole('button', { name: /45 km rest 3/ })[0]);
    expect(await screen.findByRole('region', { name: 'rest 3' })).toHaveTextContent('Rest area, Toilets');
    expect(theMap().calls.some(([name, to]) => name === 'flyTo' && to.center[0] === 37.1)).toBe(true);
  });

  test("the driver's own position is used, stays on the phone, and buzzes once near fuel", async () => {
    let move;
    Object.defineProperty(navigator, 'geolocation', { value: { watchPosition: (found) => { move = found; return 1; }, clearWatch: () => {} }, configurable: true });
    navigator.vibrate = jest.fn();
    axios.post.mockReset();
    // About 58 km of drawn line, so each drawn km counts as about 20 real ones here
    open(() => Promise.resolve({ data: { ...road, distance: { value: 81.4, unit: 'km' }, left: null, done: null } }), { stops: { unit: 'km', stops: [stop(1, 'fuel', 20), stop(2, 'fuel', 78)] } });
    expect(await screen.findByText('Share your position to see the next fuel.')).toBeInTheDocument();
    clickButton('Use my position');
    await act(async () => move({ coords: { latitude: -1.0, longitude: 37.06 } }));
    expect(screen.getByRole('alert')).toHaveTextContent(/Fuel in 8\.\d km: fuel 1/);
    await act(async () => move({ coords: { latitude: -0.99, longitude: 37.064 } }));
    expect(navigator.vibrate).toHaveBeenCalledTimes(1);
    expect(onMap('me')).toHaveLength(1);
    await act(async () => move({ coords: { latitude: 3, longitude: 37 } }));
    expect(screen.getByText(/from this road, so the next stops are not shown/)).toBeInTheDocument();
    expect(axios.post).not.toHaveBeenCalled();
  });

  describe('the rest planner', () => {
    const plan = {
      now: new Date().toISOString(), driver: 'Asha', co_driver: null, status: 'driving', since: '2026-02-05T09:00:00Z', can_choose: true,
      reasons: [['fresh', 'Still feels fresh'], ['co_driver', 'The co-driver takes over'], ['no_place', 'No safe place to stop']],
      spare_minutes: 15, choice: null, country: 'Kenya', drop_off_time: '2099-01-01T00:00:00Z', rules: 'Kenya', left_minutes: 135,
      limit: 'Driving before a 1-hour rest', options: [{ rest_minutes: 60, driving_minutes: 240 }], arrival: '2098-01-01T00:00:00Z', at: 195, speed: 60,
    };
    const rests = { unit: 'km', stops: [stop(1, 'fuel', 200), stop(2, 'rest', 240), stop(3, 'parking', 300), stop(4, 'fuel', 310), stop(5, 'rest', 500)] };
    const openPlan = (changes = {}, options = {}) => {
      axios.post.mockReset();
      open(() => Promise.resolve({ data: road }), {
        stops: rests, more: (url) => url.endsWith('/3/rest/') && Promise.resolve({ data: { ...plan, now: new Date().toISOString(), ...changes } }), ...options,
      });
    };
    const saveAs = (choice, changes = {}) => {
      axios.post.mockResolvedValue({ data: {} });
      const before = axios.get.getMockImplementation();
      axios.get.mockImplementation((url) => (url.endsWith('/3/rest/') ? Promise.resolve({ data: { ...plan, now: new Date().toISOString(), ...changes, choice } }) : before(url)));
    };
    const planner = async () => (await screen.findByRole('heading', { name: 'Rest planner' })).parentElement;

    test('names the last good place within the hours, and places to stop sooner', async () => {
      openPlan();
      // 2 hours at 60 km an hour from km 195 reaches km 315: the parking at 300, not the fuel after it
      expect(await screen.findByRole('heading', { name: 'Last good place to rest within these hours' })).toBeInTheDocument();
      expect((await planner()).querySelector('.stop-row')).toHaveTextContent('105 kmparking 3');
      expect(await planner()).toHaveTextContent('A rest of 1h 0m gives 4h 0m of driving.');
      expect(screen.getByRole('button', { name: 'I will rest at rest 2' })).toBeInTheDocument();
      expect(screen.queryByRole('alert')).toBeNull();
      saveAs({ choice: 'rest', reason: '', stop_name: 'parking 3', driving_left_minutes: 135 });
      clickButton('I will rest there');
      expect(await screen.findByText('Saved. Press Off duty when you have stopped.')).toBeInTheDocument();
      expect(axios.post.mock.calls[0][0]).toBe('http://localhost:8000/api/trips/3/rest/');
      expect(axios.post.mock.calls[0][1]).toMatchObject({ choice: 'rest', stop_name: 'parking 3' });
    });

    test('a fresh driver within the hours may go on', async () => {
      openPlan();
      fireEvent.click(await screen.findByRole('button', { name: 'I will keep driving' }));
      expect(screen.queryByRole('button', { name: 'The co-driver takes over' })).toBeNull(); // there is none
      saveAs({ choice: 'keep', reason: 'fresh', stop_name: '', driving_left_minutes: 135 });
      clickButton('Still feels fresh');
      expect(await screen.findByText(/That is fine, you are within your hours/)).toBeInTheDocument();
    });

    test('past the hours it is loud, blocks nothing and never says it is fine', async () => {
      navigator.vibrate = jest.fn();
      openPlan({ left_minutes: 0, choice: { choice: 'keep', reason: 'fresh', stop_name: '', driving_left_minutes: 100 } });
      expect(await screen.findByRole('alert')).toHaveTextContent('Your driving time is over'); // again, though they chose earlier
      expect(navigator.vibrate).toHaveBeenCalledTimes(1);
      clickButton('I will keep driving');
      saveAs({ choice: 'keep', reason: 'fresh', stop_name: '', driving_left_minutes: 0 }, { left_minutes: 0 });
      clickButton('Still feels fresh');
      expect(await screen.findByText(/Feeling fresh does not change the limit, and we cannot call this safe or legal/)).toBeInTheDocument();
      await waitFor(() => expect(screen.queryByRole('alert')).toBeNull()); // said once, not all day
      expect(screen.queryByText(/That is fine/)).toBeNull();
    });

    test('a tired driver can stop with hours left, also without a signal', async () => {
      openPlan();
      const tired = await screen.findByRole('button', { name: 'I am tired now' });
      axios.post.mockRejectedValue(new Error('Network Error'));
      fireEvent.click(tired);
      expect(await screen.findByText(/No delivery is worth more than you/)).toBeInTheDocument();
      expect(await screen.findByText(/Your choice is kept on your phone/)).toBeInTheDocument();
      expect(screen.getByRole('heading', { name: 'Nearest places to stop' })).toBeInTheDocument();
      expect(JSON.parse(localStorage.getItem('outbox'))[0]).toMatchObject({ type: 'rest', tripId: 3, data: { choice: 'tired' } });
    });

    test.each([
      ['the drop-off is near', { at: 1100 }, /drop-off is within reach/],
      ['no place is near enough', { at: 320 }, /The next one, rest 5, is 180 km away, which is too far/],
      ['the truck is not on its road', { at: null }, /do not know where the truck is/],
      ['the country is unknown', { left_minutes: null, rules: null, limit: null, options: [], country: 'Uganda' }, /do not have the driving rules for Uganda/],
      ['they are resting', { status: 'off_duty', options: [{ rest_minutes: 20, driving_minutes: 240 }] }, /Another 0h 20m gives 4h 0m of driving|Another 20m gives 4h 0m of driving/],
      ['the rests make them late', { arrival: '2099-01-02T00:00:00Z' }, /Do not make it up by skipping rest/],
    ])('says what to do when %s', async (_, changes, words) => {
      openPlan(changes);
      await waitFor(async () => expect(await planner()).toHaveTextContent(words));
      expect(screen.queryByRole('alert')).toBeNull();
    });

    test('the office sees the choice but cannot make it', async () => {
      openPlan({ can_choose: false, left_minutes: 0, choice: { choice: 'keep', reason: 'no_place', reason_name: 'No safe place to stop', stop_name: '', made_at: '2026-02-05T09:00:00Z', driving_left_minutes: 0 } }, { role: 'dispatcher' });
      expect(await screen.findByText(/Asha keeps driving: no safe place to stop/)).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'I am tired now' })).toBeNull();
      expect(screen.queryByRole('alert')).toBeNull();
    });

    test('driving since the last answer counts, even without a signal', () => {
      const old = { now: '2026-02-05T09:00:00Z', left_minutes: 60 };
      const later = new Date('2026-02-05T09:45:00Z').getTime();
      expect([minutesLeft(old, 'driving', later), minutesLeft(old, 'off_duty', later), minutesLeft(old, 'driving', later + 1e7)]).toEqual([15, 60, 0]);
    });
  });

  test('no fuel left on the way says so', async () => {
    open(() => Promise.resolve({ data: road }), { role: 'dispatcher', stops: { unit: 'km', stops: [stop(1, 'fuel', 100)] } });
    expect(await screen.findByText(/know no more fuel on the 1,000 km left/)).toBeInTheDocument();
  });

  test('night, 3D and stops can be switched, and traffic only shows with a key', async () => {
    open(() => Promise.resolve({ data: road }), { more: (url) => url.endsWith('/api/map/') && Promise.resolve({ data: { has_traffic: true } }) });
    await waitFor(() => expect(onMap('stops')).toHaveLength(4));
    clickButton('Night');
    await waitFor(() => expect(theMap().style).toMatch(/fiord/));
    expect(parts()).toEqual([['ahead', 3], ['done', 2]]); // drawn again on the new style
    clickButton('3D');
    expect(theMap().calls.filter(([name]) => name === 'setTerrain').pop()[1]).toMatchObject({ source: 'heights' });
    clickButton('Stops');
    await waitFor(() => expect(onMap('stops')).toHaveLength(0));
    clickButton('Traffic');
    expect(theMap().calls.filter(([name]) => name === 'setLayoutProperty').pop()).toEqual(['setLayoutProperty', 'traffic', 'visibility', 'visible']);
    const { transformRequest } = theMap().options;
    expect(transformRequest('http://localhost:8000/api/map/traffic/5/1/1.png').headers.Authorization).toBe('Token test-token');
    expect(transformRequest('https://tiles.openfreemap.org/planet').headers).toBeUndefined(); // the login never goes elsewhere
  });

  test('a map without a traffic key has no traffic button', async () => {
    open(() => Promise.resolve({ data: road }));
    expect(await screen.findByRole('button', { name: 'Night' })).toBeInTheDocument();
    await waitFor(() => expect(onMap('roads')).not.toHaveLength(0));
    expect(screen.queryByRole('button', { name: 'Traffic' })).toBeNull();
  });

  test('looking closer finds the stops of any place', async () => {
    const seen = [];
    open(() => Promise.resolve({ data: road }), { more: (url) => url.includes('/api/map/stops/') && seen.push(url) && Promise.resolve({ data: [stop(1, 'fuel', 1), stop(9, 'parking', 1)] }) });
    await waitFor(() => expect(onMap('stops')).toHaveLength(4));
    theMap().zoom = 12;
    await act(async () => theMap().handlers.moveend());
    await waitFor(() => expect(onMap('stops')).toHaveLength(5)); // stop 1 is not shown twice
    expect(seen).toEqual(['http://localhost:8000/api/map/stops/?west=36&south=-2&east=37&north=-1']);
  });

  test.each([
    [() => Promise.resolve({ data: { points: [] } }), /found no road between/],
    [() => Promise.reject(new Error('Network Error')), /could not load the road, so/],
  ])('says so when there is no road to show', async (answer, message) => {
    open(answer);
    expect(await screen.findByText(message)).toBeInTheDocument();
    await waitFor(() => expect(parts()).toEqual([['guess', 2]]));
  });

  test('the map page shows the office its trucks, and moves to a town', async () => {
    const line = { ...bareTrip, vehicle: 'KDA 123A', driver: 'Asha', last_seen: { lat: -1, lng: 37, at: null }, is_late: true, stage: null, duty: null };
    open(() => Promise.resolve({ data: road }), {
      role: 'owner', path: '/map',
      more: (url) => (url.endsWith('/overview/') ? Promise.resolve({ data: { ...quietDay, on_road: [line] } })
        : url.endsWith('/office/routes/') ? Promise.resolve({ data: [{ id: 3, ...road }] })
          : url.includes('/map/towns/') && Promise.resolve({ data: [{ id: 5, name: 'Voi, Kenya', lat: -3.39, lng: 38.57 }] })),
    });
    await waitFor(() => expect(onMap('trucks')[0]?.properties).toMatchObject({ name: 'KDA 123A', sign: 'reliant-truck-late' }));
    await waitFor(() => expect(parts()).toHaveLength(2));
    clickButton(/KDA 123A/);
    expect(screen.getByRole('link', { name: 'Fuel, rest and trip details' })).toHaveAttribute('href', '/trips/3');
    fireEvent.change(screen.getByLabelText('Go to a town'), { target: { value: 'Voi' } });
    fireEvent.click(await screen.findByRole('button', { name: 'Voi, Kenya' }));
    await waitFor(() => expect(theMap().calls.filter(([name]) => name === 'flyTo').pop()[1].center).toEqual([38.57, -3.39]));
  });

  test('a driver without a trip still gets a map', async () => {
    open(() => Promise.resolve({ data: road }), { path: '/map', more: (url) => url.endsWith('/cab/') && Promise.resolve({ data: quietCab }) });
    expect(await screen.findByText(/You have no trip now/)).toBeInTheDocument();
    expect(await screen.findByRole('region', { name: 'Map' })).toBeInTheDocument();
  });
});

describe('without a signal', () => {
  const API = 'http://localhost:8000/api/trips/3';
  const none = { now: '2026-02-05T12:00:00Z', company: 'Asha Haulage', left: ['arrived_pickup', 'loaded', 'left_pickup'], steps: [], stops: [] };
  const offline = new Error('Network Error');
  const serve = (steps, border = { countries: [] }) => {
    giveTrip(bareTrip);
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.endsWith('/steps/') ? Promise.resolve({ data: steps() })
      : url.endsWith('/border/') ? Promise.resolve({ data: border }) : others(url)));
  };
  const kept = () => JSON.parse(localStorage.getItem('outbox') || '[]');
  const signalReturns = () => act(async () => { window.dispatchEvent(new Event('online')); });
  beforeEach(() => axios.post.mockReset());

  test('steps are kept, and sent in order with how long ago they were', async () => {
    let now = none;
    serve(() => now);
    axios.post.mockRejectedValue(offline);
    openAs('driver', '/trips/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Arrived at pickup' }));
    expect(await screen.findByText(/No signal. This step is kept/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Loaded' })); // the next step can be pressed
    expect(await screen.findByText(/2 records are kept on this phone/)).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Left pickup' })).toHaveClass('next-step');
    await waitFor(() => expect(screen.getByRole('button', { name: 'Left pickup' })).toBeEnabled());

    localStorage.setItem('outbox', JSON.stringify(kept().map((item, index) => ({ ...item, at: Date.now() - (index ? 60 : 3600) * 1000 }))));
    axios.post.mockReset().mockImplementation(() => { now = { ...none, left: ['left_pickup'] }; return Promise.resolve({ data: now }); });
    await signalReturns();
    await waitFor(() => expect(kept()).toEqual([]));
    const sent = axios.post.mock.calls.filter(([url]) => url === `${API}/steps/`).map((call) => call[1]);
    expect(sent.map(({ kind }) => kind)).toEqual(['arrived_pickup', 'loaded']);
    expect(Math.round(sent[0].seconds_ago / 10)).toBe(360);
    await waitFor(() => expect(screen.queryByText(/kept on this phone/)).toBeNull());
  });

  test('a refused step is shown until the driver removes it', async () => {
    localStorage.setItem('outbox', JSON.stringify([
      { id: 'a', user: 'asha', type: 'step', tripId: 3, at: Date.now() - 60000, data: { kind: 'loaded' } },
      { id: 'b', user: 'someone-else', type: 'step', tripId: 9, at: Date.now(), data: { kind: 'loaded' } },
    ]));
    serve(() => none);
    axios.post.mockRejectedValue({ response: { status: 400, data: { detail: 'This trip is closed.' } } });
    openAs('driver', '/trips/3');
    expect(await screen.findByRole('alert')).toHaveTextContent('Loaded on trip 3');
    expect(screen.getByRole('alert')).toHaveTextContent('This trip is closed.');
    clickButton('Remove');
    await waitFor(() => expect(kept().map(({ id }) => id)).toEqual(['b'])); // another person's record is left alone
    expect(axios.post).toHaveBeenCalledTimes(1);
  });

  test('an ended login keeps the record and asks to log in', async () => {
    localStorage.setItem('outbox', JSON.stringify([{ id: 'a', user: 'asha', type: 'step', tripId: 3, at: Date.now(), data: { kind: 'loaded' } }]));
    serve(() => none);
    axios.post.mockRejectedValue({ response: { status: 401 } });
    openAs('driver', '/trips/3');
    await expectPath('/login');
    expect(kept()).toHaveLength(1);
  });

  test('a border is kept and the next button follows', async () => {
    serve(() => none, {
      now: '2026-02-05T10:00:00Z', countries: [{ code: 'KE', name: 'Kenya' }, { code: 'UG', name: 'Uganda' }], is_saved: true, is_well_known: true,
      checked: '2026-12-25', can_change: false, can_change_route: false, papers: [], ready: 0, counted: 0, next: { position: 0, moment: 'arrived' },
      crossings: [{ position: 0, leaves: 'Kenya', enters: 'Uganda', arrived_at: null, left_at: null, minutes: null, place: '', was_late: false }],
    });
    axios.post.mockRejectedValue(offline);
    openAs('driver', '/trips/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Arrived at the Uganda border' }));
    const left = await screen.findByRole('button', { name: 'Left the border, now in Uganda' });
    await waitFor(() => expect(left).toBeEnabled());
    fireEvent.click(left);
    expect(await screen.findByText(/at the border. Arrived .* Kept on this phone/)).toBeInTheDocument();
    expect(kept().map(({ type, data }) => [type, data.position, data.moment])).toEqual([['border', 0, 'arrived'], ['border', 0, 'left']]);
  });

  test('duty, fuel and expenses are kept too, each with a key that stops doubles', async () => {
    const log = { ...noLog, can_change: true, my_status: 'driving' };
    const fuel = { ...noFuel, can_add: true };
    const expenses = { can_change: true, kinds: [['toll', 'Toll']], currencies: ['KES'], currency: 'KES', totals: [], expenses: [] };
    giveTrip(bareTrip, log, fuel);
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.endsWith('/expenses/') ? Promise.resolve({ data: expenses }) : others(url)));
    axios.post.mockRejectedValue(offline);
    openAs('driver', '/trips/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Off duty' }));
    expect(await screen.findByText(/hours left do not count it until then/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Off duty' })).toHaveAttribute('aria-pressed', 'true');
    const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
    type(/Fuel added/, '100');
    type(/Odometer/, '2000');
    type('Total cost', '900');
    fireEvent.submit(screen.getByRole('button', { name: 'Add fill-up' }).closest('form'));
    expect(await screen.findByText(/Your fill-up is kept on your phone/)).toBeInTheDocument();
    type('What was it for?', 'toll');
    type('Amount', '50');
    clickButton('Add expense');
    expect(await screen.findByText(/This expense is kept on your phone/)).toBeInTheDocument();
    expect(screen.getAllByRole('list', { name: 'Kept on this phone' }).map((list) => list.textContent)).toEqual([
      expect.stringMatching(/Off duty. Kept/), expect.stringMatching(/100 .* for .*900/), expect.stringMatching(/Toll, KES.50/),
    ]);
    expect(screen.getByLabelText('Amount')).toHaveValue(null);

    axios.post.mockReset().mockResolvedValue({ data: {} });
    await signalReturns();
    await waitFor(() => expect(kept()).toEqual([]));
    expect(axios.post.mock.calls.map(([url]) => url.split('/').slice(-2)[0])).toEqual(['duty', 'fuel', 'expenses']);
    const keys = axios.post.mock.calls.map((call) => call[1].phone_key);
    expect(keys[0]).toBeUndefined();
    expect(new Set(keys).size).toBe(3);
    expect(keys[1].length).toBeLessThanOrEqual(40);
  });

  test('a trip that was on the home page opens later without a signal', async () => {
    const listed = { ...bareTrip, vehicle: null, client: null, distance: null, is_late: false, last_seen: { ...point, at: null } };
    giveTrip(bareTrip);
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.endsWith('/cab/') ? Promise.resolve({ data: { ...quietCab, trip: listed } }) : others(url)));
    openAs('driver', DRIVER_HOME);
    await waitFor(() => expect(localStorage.getItem('last:asha:fuel-3')).not.toBeNull());
    cleanup();
    axios.get.mockRejectedValue(offline);
    openAs('driver', '/trips/3');
    expect(await screen.findByRole('heading', { name: 'Fuel' })).toBeInTheDocument();
    expect(screen.getByText('We could not load this trip. Please check your connection.')).toBeInTheDocument();
  });

  test('a trip inside one country says nothing about borders', async () => {
    serve(() => none);
    openAs('driver', '/trips/3');
    await screen.findByRole('button', { name: 'Arrived at pickup' });
    cleanup();
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (/border|steps/.test(url) ? Promise.reject(offline) : others(url)));
    openAs('driver', '/trips/3');
    expect(await screen.findByText(/could not load the steps/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Arrived at pickup' })).toBeInTheDocument();
    expect(screen.queryByText(/could not load the border papers/)).toBeNull();
  });

  test("the driver's home opens with the last answer, which logging out removes", async () => {
    openAs('driver', DRIVER_HOME);
    expect(await screen.findByText(/No trips are waiting for you/)).toBeInTheDocument();
    cleanup();
    axios.get.mockRejectedValue(offline);
    openAs('driver', DRIVER_HOME);
    expect(await screen.findByText(/No trips are waiting for you/)).toBeInTheDocument();
    expect(screen.getByText(/could not load your latest details/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole('button', { name: /log ?out/i })[0]);
    await waitFor(() => expect(Object.keys(localStorage).filter((key) => key.startsWith('last:'))).toEqual([]));
  });
});

describe('client requests and shared trips', () => {
  const API = 'http://localhost:8000/api';
  const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const request = {
    id: 7, status: 'open', company_name: 'Tea Exports', contact_person: 'Mary', phone: '+254 711 000 111', email: 'mary@example.com',
    pickup_date: '2030-01-05', drop_off_date: '2030-01-06', cargo: 'Tea chests', quantity: 40, weight_kg: 9000, notes: 'Keep dry',
    created_at: '2026-02-05T08:00:00Z', decided_at: null, decided_by: null, trip: null, client: null, same_name: true,
    pickup: { id: 11, name: 'Embu' }, drop_off: { id: 12, name: 'Voi' },
  };
  const office = (extra = {}) => {
    const pages = {
      '/requests/link/': { code: null }, '/requests/7/': request, '/requests/?show=open&page=1': { requests: [request], more: false },
      '/units/': { distance: 'km' }, '/vehicles/': [], '/clients/': [], '/share/': { code: null },
      '/drivers/': { drivers: [{ id: 1, name: 'Asha Test', can_drive: true }], without_profile: [] }, ...extra,
    };
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => {
      const page = Object.keys(pages).find((end) => url.endsWith(end));
      return page ? Promise.resolve({ data: pages[page] }) : others(url);
    });
  };
  const followed = {
    company: 'Asha Haulage', trip: 3, status: 'in_progress', now: '2026-02-05T10:00:00Z', pickup: 'Embu', drop_off: 'Voi', progress: 0.4,
    pickup_time: '2026-02-05T06:00:00Z', drop_off_time: '2026-02-05T14:00:00Z', is_late: false, truck: 'KDA 123A',
    last_seen: { place: 'Thika', at: '2026-02-05T09:00:00Z' }, cargo: [{ description: 'Tea chests', quantity: 40 }],
    steps: [{ kind: 'left_pickup', happened_at: '2026-02-05T07:00:00Z', place: 'Embu' }], delivery: null,
  };
  beforeEach(() => { axios.post.mockReset(); axios.delete.mockReset(); });

  test('a client asks for a truck without logging in', async () => {
    axios.post.mockImplementation((url, body) => Promise.resolve({ data: url.endsWith('/towns/')
      ? [{ id: body.q === 'Emb' ? 11 : 12, name: body.q === 'Emb' ? 'Embu, Kenya' : 'Voi, Kenya' }]
      : body.cargo ? { company: 'Asha Haulage', reference: 7 } : { company: 'Asha Haulage' } }));
    openAs(null, '/request#secret-code');
    expect(await screen.findByText(/Your request goes to Asha Haulage/)).toBeInTheDocument();
    type('Pickup town', 'Emb');
    fireEvent.click(await screen.findByRole('button', { name: 'Embu, Kenya' }));
    type('Pickup day', '2030-01-05');
    type('What is the cargo?', 'Tea chests');
    type('Your company', 'Tea Exports');
    type('Your name', 'Mary');
    clickButton('Send request');
    expect(await screen.findByText(/Give a phone number or an email, so/)).toBeInTheDocument();
    expect(screen.getByText('Choose a town from the list.')).toBeInTheDocument();
    type('Drop-off town', 'Voi');
    fireEvent.click(await screen.findByRole('button', { name: 'Voi, Kenya' }));
    type('Email', 'mary@example.com');
    clickButton('Send request');
    expect(await screen.findByText(/has it as request 7/)).toBeInTheDocument();
    const [url, body, config] = axios.post.mock.calls.pop();
    expect([url, config]).toEqual([`${API}/ask/`, undefined]);
    expect(body).toMatchObject({ code: 'secret-code', pickup_town: 11, drop_off_town: 12, pickup_date: '2030-01-05', drop_off_date: null, weight_kg: null });
  });

  test.each([['/request#old', 'Ask for a truck'], ['/follow#old', 'Follow a delivery'], ['/bill#old', 'Your invoice'], ['/statement#old', 'Your statement']])('%s says when the link is off', async (path, title) => {
    axios.post.mockRejectedValue({ response: { status: 404, data: { detail: 'This link does not work any more.' } } });
    openAs(null, path);
    expect(await screen.findByText('This link does not work any more.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: title })).toBeInTheDocument();
  });

  test('an owner sees how a client pays before accepting', async () => {
    const payments = { counted: 4, enough: 3, usual_days: 12, late: 4, owed: [{ currency: 'KES', amount: '5000.00', overdue: '3000.00' }], overdue: ['INV-0001'], oldest_days: 20, level: 'owes' };
    office({ '/requests/?show=open&page=1': { requests: [{ ...request, payments }], more: false } });
    openAs('owner', '/requests');
    expect(await screen.findByText('How they pay: usually 12 days late')).toBeInTheDocument();
    expect(screen.getByText(/owe you now: KES\s5,000.00. 1 overdue, the oldest by 20 days. This is your client with the same name/)).toBeInTheDocument();
    expect(screen.getByText('Owes you')).toHaveClass('late');
  });

  test('the office accepts a request on a filled-in trip form', async () => {
    office();
    openAs('dispatcher', '/requests');
    expect(await screen.findByText(/already have a client called Tea Exports/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('link', { name: 'Accept and plan the trip' }));
    expect(await screen.findByLabelText('Pickup town')).toHaveValue('Embu');
    expect(screen.getByLabelText('Pickup time')).toHaveValue('2030-01-05T08:00');
    expect(screen.getByRole('option', { name: 'Add Tea Exports as a new client' }).selected).toBe(true);
    type('Driver', '1');
    axios.post.mockResolvedValue({ data: { id: 3 } });
    clickButton('Save trip');
    await expectPath('/trips/3');
    const [url, body] = axios.post.mock.calls[0];
    expect(url).toBe(`${API}/office/requests/7/accept/`);
    expect(body).toMatchObject({
      pickup_town: 11, drop_off_town: 12, driver: 1, client: null, new_client: true,
      cargo: [{ description: 'Tea chests', quantity: 40, weight_kg: 9000, notes: 'Keep dry' }],
    });
  });

  const figure = (value, source, note = '') => ({ value, source, note });
  const estimate = {
    units: { distance: 'km', volume: 'litre', consumption: 'litres per 100 km', volume_per_gallon: null }, currency: 'KES', currencies: ['KES', 'USD'],
    distance: 500, has_ferry: false, speed: 60, working_hours: 10, has_usual: false, saved: null,
    figures: {
      consumption: figure('30', 'records', '900 km between full tanks'), fuel_price: figure('200', 'records', 'your last 4 fill-ups'),
      road_rate: figure('10', 'records', 'the expenses of 3 trips'), truck_rate: figure('', 'none'), day_rate: figure('5000', 'yours'),
      empty_percent: figure('100', 'start'), profit_percent: figure('20', 'start'), stop_hours: figure('2', 'start'),
    },
    before: [{ trip: 9, client: 'Coffee Ltd', day: '2026-01-05T08:00:00Z', price: '90000.00', currency: 'KES' }],
  };

  test('the official fuel price is named, also beside a typed one', async () => {
    const note = 'EPRA, the most allowed in Nairobi, from 15 Dec 2026, with VAT';
    const withFuel = (fuel) => ({ ...estimate, figures: { ...estimate.figures, fuel_price: fuel } });
    office({ '/requests/7/estimate/': withFuel(figure('224.76', 'official', note)) });
    openAs('owner', '/requests');
    fireEvent.click(await screen.findByRole('button', { name: 'Work out a price' }));
    expect(await screen.findByText(`Official price: ${note}`)).toBeInTheDocument();
    clickButton('Close');
    office({ '/requests/7/estimate/': withFuel(figure('190', 'yours', `Official price: 224.76 (${note})`)) });
    fireEvent.click(await screen.findByRole('button', { name: 'Work out a price' }));
    expect(await screen.findByText(`Your usual figure. Official price: 224.76 (${note})`)).toBeInTheDocument();
  });

  test('an owner works out a price, changes the figures and saves it', async () => {
    office({ '/requests/7/estimate/': estimate, '/requests/7/estimate/?currency=KES': estimate });
    axios.put.mockReset();
    axios.put.mockResolvedValue({ data: {} });
    openAs('owner', '/requests');
    fireEvent.click(await screen.findByRole('button', { name: 'Work out a price' }));
    // 1,000 km: 300 litres = 60,000, road 10,000, and 2 days = 10,000. With 20% profit that is 100,000.
    expect(await screen.findByText(/You would keep KES\s20,000.00, 20%/)).toBeInTheDocument();
    expect(screen.getByText(/Not counted: repairs, tyres and service/)).toBeInTheDocument();
    expect(screen.getByText('From your records: your last 4 fill-ups')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Coffee Ltd' })).toHaveAttribute('href', '/trips/9');

    type('Driving back empty (%)', '0');
    expect(screen.getByText('Changed for this job. Usually 100')).toBeInTheDocument();
    expect(screen.getByText('Worked out: 1.5')).toBeInTheDocument(); // 42,500 in all
    type('Price without tax (KES)', '40000');
    expect(screen.getByText(/You would lose KES\s2,500.00/)).toBeInTheDocument();
    type('Price without tax (KES)', '50000');
    clickButton('Save this price');
    expect(await screen.findByText(/The client has not been told/)).toBeInTheDocument();
    const [url, body] = axios.put.mock.calls[0];
    expect(url).toBe(`${API}/office/requests/7/estimate/`);
    expect(body).toMatchObject({ currency: 'KES', distance: 500, empty_percent: '0', truck_rate: null, days: null, price: '50000.00' });
    expect(screen.getByText(/Your price:/)).toHaveTextContent('50,000.00');
    expect(decodeURIComponent(screen.getAllByRole('link', { name: 'Open in email' })[0].href)).toMatch(/Our price is KES\s50,000.00, without tax/);

    type('Fuel price for one litre', '210');
    clickButton('Save as my usual figures');
    expect(await screen.findByText(/The next request starts with them/)).toBeInTheDocument();
    // What the records say is left out, so it keeps following them
    expect(axios.put.mock.calls[1]).toEqual([`${API}/office/usual-costs/`, { currency: 'KES', fuel_price: '210', day_rate: '5000', empty_percent: '0' }, expect.anything()]);
  });

  test('a dispatcher sees nothing about prices', async () => {
    office();
    openAs('dispatcher', '/requests');
    expect(await screen.findByRole('link', { name: 'Accept and plan the trip' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Work out a price' })).toBeNull();
  });

  test('prices are rounded up, and miles per gallon work the other way round', () => {
    expect([61843, 100000, 999.1, 0.128, 0].map(roundUp)).toEqual([61900, 100000, 1000, 0.13, 0]);
    const form = { distance: '600', empty_percent: '', consumption: '6', fuel_price: '4', road_rate: '', truck_rate: '', day_rate: '', days: '', stop_hours: '', extra: '', profit_percent: '', price: '' };
    const data = { units: { volume_per_gallon: 1 }, speed: 50, working_hours: 10 };
    expect(workOut(form, data)).toMatchObject({ volume: 100, cost: 400, price: 400, profit: 0, days: 1.5 });
    expect(workOut({ ...form, consumption: '' }, data).cost).toBe(0);
  });

  test('a known client is already chosen, and an answered request cannot be accepted again', async () => {
    office({ '/requests/7/': { ...request, client: 5, same_name: false }, '/clients/': [{ id: 5, company_name: 'Tea Exports' }] });
    openAs('owner', '/trips/new?request=7');
    expect(await screen.findByLabelText('Client')).toHaveValue('5');
    expect(screen.queryByRole('option', { name: /as a new client/ })).toBeNull();
    cleanup();
    office({ '/requests/7/': { ...request, status: 'accepted' } });
    openAs('owner', '/trips/new?request=7');
    expect(await screen.findByText(/already answered this request/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save trip' })).toBeNull();
  });

  test('declining asks first', async () => {
    office();
    window.confirm = jest.fn(() => false);
    openAs('owner', '/requests');
    fireEvent.click(await screen.findByRole('button', { name: 'Decline' }));
    expect(axios.post).not.toHaveBeenCalled();
    window.confirm.mockReturnValue(true);
    axios.post.mockResolvedValue({ data: {} });
    office({ '/requests/?show=open&page=1': { requests: [], more: false } });
    clickButton('Decline');
    expect(await screen.findByText(/No requests to answer/)).toBeInTheDocument();
    expect(axios.post.mock.calls[0][0]).toBe(`${API}/office/requests/7/decline/`);
  });

  test('the office shares a trip and stops again, and drivers cannot', async () => {
    giveTrip(bareTrip);
    office();
    openAs('dispatcher', '/trips/3');
    axios.post.mockResolvedValue({ data: { code: 'abc' } });
    fireEvent.click(await screen.findByRole('button', { name: 'Create a share link' }));
    expect(await screen.findByLabelText(/Private link for this trip/)).toHaveValue('http://localhost/follow#abc');
    expect(screen.getByRole('link', { name: 'Open in WhatsApp' }).getAttribute('href')).toContain(encodeURIComponent('/follow#abc'));
    window.confirm = jest.fn(() => true);
    axios.delete.mockResolvedValue({ data: { code: null } });
    clickButton('Stop sharing');
    expect(await screen.findByText(/old link no longer works/)).toBeInTheDocument();
    expect(axios.delete.mock.calls[0][0]).toBe(`${API}/office/trips/3/share/`);
    cleanup();
    openAs('driver', '/trips/3');
    await screen.findByRole('heading', { name: 'Fuel' });
    expect(screen.queryByText('Share with the client')).toBeNull();
  });

  const soon = { state: 'on_way', at: '2026-02-05T16:00:00Z', from: '2026-02-05T15:00:00Z', to: '2026-02-05T17:00:00Z', late_minutes: 120, counts_rests: true, unknown_borders: 1 };
  test.each([
    ['a late truck', { ...soon }, [/In about 6h 0m/, /About 2h 0m later than planned/, /with rest stops/, /Waiting at the border is not counted/]],
    ['an early truck', { ...soon, at: '2026-02-05T12:00:00Z', late_minutes: 0, unknown_borders: 0, counts_rests: false }, [/may wait until then/, /Rest stops are not counted/]],
    ['a truck that is nearly there', { ...soon, at: '2026-02-05T10:00:00Z', late_minutes: 0 }, [/Any moment now/]],
    ['a truck that may need a night of rest', { ...soon, is_wide: true }, [/It could be as late as/, /At least 2h 0m later/]],
    ['a truck at the pickup', { ...soon, state: 'loading' }, [/still at the pickup/]],
    ['an old record', { state: 'unknown' }, [/We cannot say right now/]],
    ['a truck at the drop-off', { state: 'arrived', at: '2026-02-05T09:50:00Z' }, [/The truck is at the drop-off/]],
  ])('a client reads the arrival of %s', async (_, expected, lines) => {
    axios.post.mockResolvedValue({ data: { ...followed, expected } });
    openAs(null, '/follow#abc');
    await screen.findByRole('heading', { name: 'Embu to Voi' });
    lines.forEach((line) => expect(screen.getByText(line)).toBeInTheDocument());
    expect(screen.queryByText('At the drop-off') !== null).toBe(expected.state === 'arrived');
  });

  test('a client follows a trip to its signature', async () => {
    axios.post.mockResolvedValue({ data: followed });
    openAs(null, '/follow#abc');
    expect(await screen.findByRole('heading', { name: 'Embu to Voi' })).toBeInTheDocument();
    expect(axios.post).toHaveBeenCalledWith(`${API}/follow/`, { code: 'abc' });
    expect(screen.getByText('On the way')).toBeInTheDocument();
    expect(screen.getByText('Thika')).toBeInTheDocument();
    cleanup();
    axios.post.mockResolvedValue({ data: { ...followed, progress: 1, last_seen: null, delivery: { receiver_name: 'John', happened_at: '2026-02-05T13:00:00Z', signature: [[[1, 1], [5, 5]]] } } });
    openAs(null, '/follow#abc');
    expect(await screen.findByText('Proof of delivery')).toBeInTheDocument();
    expect(screen.getByLabelText('Signature of John')).toBeInTheDocument();
  });
});

describe('border papers', () => {
  const API = 'http://localhost:8000/api';
  const passport = {
    key: 'passport@driver1', who: 'driver', owner: 'Asha Test', name: 'Passport', why: 'Valid for the whole trip.', depends: false,
    source: 'GOV.UK', url: 'https://www.gov.uk/x', is_official: true, status: null, runs_out: null, is_own: false, is_open: true,
  };
  const fuel = { ...passport, key: 'dangerous', who: 'cargo', owner: '', name: 'Dangerous goods papers', depends: true, source: '', url: '', is_official: false, is_open: false };
  const pack = {
    now: '2026-02-05T10:00:00Z', countries: [{ code: 'KE', name: 'Kenya' }, { code: 'UG', name: 'Uganda' }],
    is_saved: false, is_well_known: true, checked: '2026-12-25', can_change: true, can_change_route: true,
    crossings: [{ position: 0, leaves: 'Kenya', enters: 'Uganda', arrived_at: null, left_at: null, minutes: null, place: '' }],
    next: null, papers: [passport, fuel], ready: 0, counted: 1,
  };
  const give = (border) => {
    giveTrip(bareTrip);
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => {
      if (url.endsWith('/border/')) return Promise.resolve({ data: border });
      if (url.endsWith('/share/')) return Promise.resolve({ data: { code: null } });
      if (url.endsWith('/countries/')) return Promise.resolve({ data: [{ code: 'KE', name: 'Kenya' }, { code: 'UG', name: 'Uganda' }, { code: 'TZ', name: 'Tanzania' }] });
      return others(url);
    });
  };
  beforeEach(() => { axios.post.mockReset(); axios.put.mockReset(); });

  test('the office marks a paper, adds one and changes the route', async () => {
    give(pack);
    openAs('dispatcher', '/trips/3');
    expect(await screen.findByText('0 of 1 ready')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'GOV.UK' })).toHaveAttribute('href', 'https://www.gov.uk/x');
    expect(screen.getByText('Only for some trips (1)')).toBeInTheDocument();
    axios.post.mockResolvedValue({ data: {} });
    give({ ...pack, ready: 1, papers: [{ ...passport, status: 'ready', is_open: false }] });
    fireEvent.change(screen.getByLabelText('Passport, Asha Test'), { target: { value: 'ready' } });
    expect(await screen.findByText('1 of 1 ready')).toBeInTheDocument();
    expect(axios.post.mock.calls.pop().slice(0, 2)).toEqual([`${API}/office/trips/3/border/papers/`, { key: 'passport@driver1', status: 'ready' }]);
    fireEvent.change(screen.getByLabelText(/ask for something else/), { target: { value: 'Tea letter' } });
    clickButton('Add this paper');
    expect(await screen.findByText('The paper was added.')).toBeInTheDocument();
    expect(axios.post.mock.calls.pop()[1]).toEqual({ name: 'Tea letter' });
    clickButton('Change the route');
    clickButton('Add a country');
    await screen.findByRole('option', { name: 'Tanzania' });
    fireEvent.change(screen.getByLabelText('Country 1 on the way'), { target: { value: 'TZ' } });
    axios.put.mockResolvedValue({ data: {} });
    clickButton('Save the route');
    expect(await screen.findByText('The route was saved.')).toBeInTheDocument();
    expect(axios.put.mock.calls[0].slice(0, 2)).toEqual([`${API}/office/trips/3/border/route/`, { countries: ['KE', 'TZ', 'UG'] }]);
  });

  test('a driver records the border and cannot mark papers', async () => {
    give({ ...pack, can_change: false, can_change_route: false, next: { position: 0, moment: 'arrived' }, papers: [{ ...passport, runs_out: '2026-02-05' }] });
    openAs('driver', '/trips/3');
    const button = await screen.findByRole('button', { name: 'Arrived at the Uganda border' });
    expect(screen.getByText(/runs out on Feb 5, 2026/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Passport, Asha Test')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Change the route' })).toBeNull();
    axios.post.mockResolvedValue({ data: {} });
    give({
      ...pack, can_change: false, can_change_route: false, next: { position: 0, moment: 'left' },
      crossings: [{ ...pack.crossings[0], arrived_at: '2026-02-05T08:00:00Z', minutes: 120, place: 'Malaba' }],
    });
    fireEvent.click(button);
    expect(await screen.findByRole('button', { name: 'Left the border, now in Uganda' })).toBeInTheDocument();
    expect(screen.getByText(/near Malaba. Waiting for 2h 0m/)).toBeInTheDocument();
    expect(axios.post.mock.calls[0][1]).toMatchObject({ position: 0, moment: 'arrived' });
  });

  test('a trip inside one country shows no border papers', async () => {
    give({ countries: [], now: pack.now });
    openAs('owner', '/trips/3');
    await screen.findByRole('heading', { name: 'Fuel' });
    expect(screen.queryByText(/Border papers/)).toBeNull();
  });

  test('any two countries can be looked up', async () => {
    give(pack);
    openAs('owner', '/borders');
    await screen.findAllByRole('option', { name: 'Kenya' });
    fireEvent.change(screen.getByLabelText('From'), { target: { value: 'KE' } });
    fireEvent.change(screen.getByLabelText('To'), { target: { value: 'UG' } });
    const { status, ...paper } = passport;
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.includes('/office/borders/') ? Promise.resolve({ data: {
      countries: pack.countries, truck: 'KE', checked: '2026-12-25', is_well_known: false, papers: [{ ...paper, is_open: undefined }],
      crossings: [{ leaves: 'Kenya', enters: 'Uganda', times: 2, minutes: 300, is_neighbour: true }],
    } }) : others(url)));
    clickButton('Show the papers');
    expect(await screen.findByRole('heading', { name: 'Kenya to Uganda' })).toBeInTheDocument();
    expect(screen.getByText(/5h 0m on average, over 2 crossings/)).toBeInTheDocument();
    expect(screen.getByText(/not found one official list/)).toBeInTheDocument();
    expect(axios.get.mock.calls.map(([url]) => url)).toContain(`${API}/office/borders/?from=KE&to=UG&truck=KE`);
  });
});

describe('regular trips', () => {
  const API = 'http://localhost:8000/api/office/regular/';
  const waiting = { day: '2026-12-28', pickup_time: '2026-12-28T08:00:00+03:00', drop_off_time: '2026-12-29T18:00:00+03:00', trip: null, driver: null, truck: null, state: 'waiting', is_preparing: true };
  const regular = {
    id: 2, weekdays: [0, 3], every_weeks: 1, starts_on: '2026-12-20', ends_on: null, pickup_clock: '08:00:00', drop_off_days: 1, drop_off_clock: '18:00:00',
    client: null, driver: null, vehicle: null, cargo: 'Tea chests', quantity: 30, weight_kg: 9000, notes: '', price: '500.00', price_currency: 'KES', prepare_days: 5,
    ask_driver: true, is_paused: false, pickup: { id: 11, name: 'Nairobi' }, drop_off: { id: 12, name: 'Mombasa' }, client_name: null, driver_name: null, truck_name: null,
    days: [waiting, { ...waiting, day: '2026-12-31', state: 'planned', trip: 9, driver: 'Asha Test' }, { ...waiting, day: '2027-01-04', state: 'skipped' }],
  };
  const answer = (extra = {}) => axios.get.mockImplementation((url) => Promise.resolve({ data: Object.entries(extra).find(([part]) => url.includes(part))?.[1]
    ?? (url === API ? [regular] : url.endsWith('/regular/2/') ? regular : url.includes('/drivers/') ? { drivers: [{ id: 4, name: 'Asha Test', can_drive: true }] }
      : url.includes('/countries/') ? [{ code: 'KE', name: 'Kenya', currency: 'KES' }] : url.includes('/units/') ? { distance: 'km' } : []) }));
  beforeEach(() => { axios.post.mockReset(); axios.patch.mockReset(); axios.delete.mockReset(); });

  test('the days are listed in local time, and can be skipped or brought back', async () => {
    answer();
    openAs('dispatcher', '/regular');
    expect(await screen.findByText('Every Monday and Thursday')).toBeInTheDocument();
    expect(screen.getAllByText(/08:00 pickup/)).toHaveLength(3);
    expect(screen.getByRole('link', { name: 'Open trip 9' })).toHaveAttribute('href', '/trips/9');
    axios.post.mockResolvedValue({});
    clickButton(/^Skip /);
    await waitFor(() => expect(axios.post.mock.calls[0].slice(0, 2)).toEqual([`${API}2/days/2026-12-28/`, { skip: true }]));
    axios.delete.mockRejectedValue({ response: { status: 400, data: { detail: 'Only a skipped day.' } } });
    await waitFor(() => expect(screen.getByRole('button', { name: /^Bring back / })).toBeEnabled());
    clickButton(/^Bring back /);
    expect(await screen.findByText('Only a skipped day.')).toBeInTheDocument();
    expect(axios.delete.mock.calls[0][0]).toBe(`${API}2/days/2027-01-04/`);
  });

  test('an owner changes one, and the days are needed', async () => {
    answer();
    openAs('owner', '/regular/2/edit');
    fireEvent.click(await screen.findByLabelText('Monday'));
    fireEvent.click(screen.getByLabelText('Thursday'));
    clickButton('Save regular trip');
    expect(await screen.findByText('Choose at least one day.')).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('Friday'));
    axios.patch.mockResolvedValue({ data: regular });
    clickButton('Save regular trip');
    await expectPath('/regular');
    const [url, body] = axios.patch.mock.calls[0];
    expect(url).toBe(`${API}2/`);
    expect(body).toMatchObject({ weekdays: [4], pickup_town: 11, drop_off_town: 12, pickup_clock: '08:00', client: null, price: '500.00', price_currency: 'KES' });
  });

  test('a dispatcher repeats a trip without seeing a price', async () => {
    const { id, price, price_currency, days, ...rest } = regular;
    answer({ '/regular/from/3/': { ...rest, weekdays: [2] } });
    openAs('dispatcher', '/regular/new?trip=3');
    expect(await screen.findByLabelText('Wednesday')).toBeChecked();
    expect(screen.queryByLabelText(/Price for each trip/)).toBeNull();
    axios.post.mockResolvedValue({ data: regular });
    clickButton('Save regular trip');
    await waitFor(() => expect(axios.post).toHaveBeenCalled());
    expect(axios.post.mock.calls[0][0]).toBe(API);
    expect(axios.post.mock.calls[0][1]).not.toHaveProperty('price');
  });

  test('the days the agent noticed are chosen already', async () => {
    const { id, days, ...rest } = regular;
    answer({ '/regular/from/3/': { ...rest, weekdays: [2] } });
    openAs('owner', '/regular/new?trip=3&days=0,4,9');
    expect(await screen.findByLabelText('Monday')).toBeChecked();
    expect(screen.getByLabelText('Friday')).toBeChecked();
    expect(screen.getByLabelText('Wednesday')).not.toBeChecked();
  });

  test('one day opens filled in, and says when someone else was first', async () => {
    answer({ '/days/2026-12-28/': { ...waiting, pickup: regular.pickup, drop_off: regular.drop_off, client: null, driver: 4, vehicle: null, ask_driver: true, cargo: [] } });
    openAs('dispatcher', '/trips/new?regular=2&day=2026-12-28');
    expect(await screen.findByText(/counts for this day only/)).toBeInTheDocument();
    expect(screen.getByLabelText('Driver')).toHaveValue('4');
    axios.post.mockRejectedValue({ response: { status: 400, data: { detail: 'This day was already planned or skipped.' } } });
    clickButton('Save trip');
    expect(await screen.findByText('This day was already planned or skipped.')).toBeInTheDocument();
    expect(axios.post.mock.calls[0][0]).toBe(`${API}2/days/2026-12-28/`);
    expect(axios.post.mock.calls[0][1]).toMatchObject({ pickup_town: 11, drop_off_town: 12, driver: 4 });
  });

  test('the agent shows who gets it, and can skip the day', async () => {
    const line = {
      id: 8, title: 'Regular trip to plan: Nairobi to Mombasa, Monday 28 Dec 2026', reason: 'KAA 1 is already in the pickup town.', action: 'regular', link: '/trips/new?regular=2&day=2026-12-28',
      message: '', status: 'open', urgent: false, version: 'v1', result: '',
      offer: { next: { driver: { id: 4, name: 'Asha Test' }, truck: { id: 1, name: 'KAA 1' } }, regular: { ...waiting, id: 2, client: 'Tea', cargo: 'Tea chests', is_soon: false } },
    };
    answer({ '/api/agent/': { suggestions: [line], total: 1 } });
    openAs('owner', '/agent');
    expect(await screen.findByText(/Pickup 08:00.*Tea chests/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Approve: create this trip' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Change it first' })).toHaveAttribute('href', line.link);
    axios.post.mockResolvedValue({ data: { ...line, status: 'dismissed', result: 'This day is skipped.' } });
    clickButton('Skip this day');
    expect(await screen.findByText('This day is skipped.')).toBeInTheDocument();
  });
});

describe('operations agent', () => {
  const URL = 'http://localhost:8000/api/agent/';
  const late = {
    id: 5, title: 'Past its drop-off time: Juja to Embu', reason: 'The drop-off was planned 4h 0m ago.', action: 'message', link: '/trips/3',
    message: 'Hello Mary & all', offer: { contact: { name: 'Mary', phone: '+254 711 000 111', email: 'mary@example.com' } },
    status: 'open', urgent: true, version: 'abc', created_at: '2026-02-05T08:00:00Z', decided_at: null, decided_by: null, result: '',
  };
  const swap = { ...late, id: 6, title: 'BAD should not take this trip', action: 'swap_truck', message: '', offer: { truck: { id: 2, from: 'BAD', to: 'B1' } }, version: 'def' };
  const answer = (...lists) => {
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.includes('/api/agent/')
      ? Promise.resolve({ data: { suggestions: lists.length > 1 ? lists.shift() : lists[0], total: 7, more: false } }) : others(url)));
  };
  const card = async (title) => within((await screen.findByRole('heading', { name: title })).closest('li'));
  beforeEach(() => axios.post.mockReset());

  test('an answer to a client can be changed, and is shown to them', async () => {
    const reply = { ...late, action: 'reply', title: 'Tea has a question about INV-0004' };
    answer([reply], []);
    openAs('owner', '/agent');
    fireEvent.change(await screen.findByLabelText('Answer, which you can change'), { target: { value: 'It waited.' } });
    axios.post.mockResolvedValue({ data: { ...reply, message: 'It waited.', status: 'approved', result: 'On their page.' } });
    clickButton('Approve: show them this answer');
    expect(await screen.findByText(/The app does not tell them/)).toBeInTheDocument();
    expect(axios.post.mock.calls[0][1]).toEqual({ decision: 'approve', version: 'abc', message: 'It waited.' });
  });

  test('a message can be changed, approved, and then opened to send', async () => {
    answer([late, swap], [swap]);
    openAs('dispatcher', '/agent');
    const box = await screen.findByLabelText('Message, which you can change');
    expect(box).toHaveValue('Hello Mary & all');
    fireEvent.change(box, { target: { value: 'New words & more' } });
    axios.post.mockResolvedValue({ data: { ...late, message: 'New words & more', status: 'approved', result: 'The message was approved, to be sent by a person.' } });
    clickButton('Approve this message');
    expect(await screen.findByText('It is not sent yet.')).toBeInTheDocument();
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual([`${URL}5/`, { decision: 'approve', version: 'abc', message: 'New words & more' }]);
    expect(screen.getByRole('link', { name: 'Open in WhatsApp' })).toHaveAttribute('href', 'https://wa.me/254711000111?text=New%20words%20%26%20more');
    expect(screen.getByRole('link', { name: 'Open in email' }).getAttribute('href')).toMatch(/^mailto:mary%40example\.com\?subject=.*&body=New%20words%20%26%20more$/);
    await waitFor(() => expect(screen.queryByLabelText('Message, which you can change')).toBeNull());
  });

  test('an empty message cannot be approved', async () => {
    answer([late]);
    openAs('owner', '/agent');
    fireEvent.change(await screen.findByLabelText('Message, which you can change'), { target: { value: ' ' } });
    expect(screen.getByRole('button', { name: 'Approve this message' })).toBeDisabled();
  });

  test('shows exactly what will change, and why it was refused', async () => {
    answer([swap]);
    openAs('owner', '/agent');
    const one = await card(/BAD should not take/);
    expect(one.getByText('B1')).toBeInTheDocument();
    axios.post.mockRejectedValueOnce({ response: { status: 400, data: { detail: 'This suggestion has changed.' } } });
    fireEvent.click(one.getByRole('button', { name: 'Approve: change the truck' }));
    expect(await screen.findByText('This suggestion has changed.')).toBeInTheDocument();
    expect(screen.queryByText(/was changed from/)).toBeNull();
  });

  test('one can be dismissed', async () => {
    answer([swap], []);
    openAs('owner', '/agent');
    axios.post.mockResolvedValue({ data: { ...swap, status: 'dismissed' } });
    fireEvent.click((await card(/BAD should not take/)).getByRole('button', { name: 'Dismiss' }));
    expect(await screen.findByText(/will not be suggested again/)).toBeInTheDocument();
    expect(axios.post.mock.calls[0][1]).toEqual({ decision: 'dismiss', version: 'def' });
  });

  test('the history says who decided what', async () => {
    answer([{ ...swap, status: 'approved', decided_by: 'Asha Test', decided_at: '2026-02-05T09:00:00Z', result: 'The truck was changed from BAD to B1.' }]);
    openAs('owner', '/agent');
    fireEvent.click(await screen.findByRole('button', { name: 'History' }));
    expect(await screen.findByText(/The truck was changed from BAD to B1\. \| Approved by Asha Test/)).toBeInTheDocument();
    expect(axios.get.mock.calls.some(([url]) => url === `${URL}?show=history&page=1`)).toBe(true);
  });

  test('questions are answered from the records, with the way to the fix', async () => {
    const others = axios.get.getMockImplementation();
    const row = { name: 'Juja to Embu', text: 'The drop-off was planned 4h 0m ago.', link: '/trips/3', status: 'expired', fix: 5 };
    const answers = [
      { key: 'problems', question: "What are today's biggest problems?", count: 1, text: '1 thing is waiting.', note: '', rows: [], more: 0 },
      { key: 'late', question: 'Which trips are late?', count: 2, text: '2 trips are late now.', note: 'By the plan.', rows: [row, { ...row, name: 'Embu to Juja', link: '/trips/4', fix: 99 }], more: 3 },
    ];
    axios.get.mockImplementation((url) => (url === `${URL}today/`
      ? Promise.resolve({ data: { suggestions: [late], total: 1, briefing: '2 trucks are on the road.', checked_at: '2026-02-05T08:00:00Z', answers } }) : others(url)));
    openAs('owner', '/agent');
    expect(await screen.findByText('2 trucks are on the road.')).toBeInTheDocument();
    expect(screen.getByText('1 thing is waiting.')).toBeInTheDocument();
    const question = screen.getByRole('button', { name: '2 Which trips are late?' });
    fireEvent.click(question);
    expect(question).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('2 trips are late now.')).toBeInTheDocument();
    expect(screen.getByText('And 3 more.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Embu to Juja' })).toHaveAttribute('href', '/trips/4');
    expect(screen.queryByRole('button', { name: 'See the fix for Embu to Juja' })).toBeNull(); // already decided
    fireEvent.click(screen.getByRole('button', { name: 'See the fix for Juja to Embu' }));
    expect((await screen.findByRole('heading', { name: /Past its drop-off time/ })).closest('li')).toHaveFocus();
  });

  test('the control room shows the most urgent ones', async () => {
    answer([late, swap]);
    openAs('dispatcher', ADMIN_HOME);
    expect(await screen.findByText('Needs you today (7)')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('link', { name: 'See all, with the fix ready' }));
    await expectPath('/agent');
  });
});

describe('money', () => {
  const TRIP = 'http://localhost:8000/api/trips/3';
  const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const expenses = {
    can_change: true, kinds: [['toll', 'Toll'], ['border', 'Border fee']], currencies: ['KES', 'USD'], currency: 'KES',
    totals: [{ currency: 'KES', amount: '500.00' }],
    expenses: [{ id: 9, kind: 'Toll', amount: '500.00', currency: 'KES', spent_at: '2026-02-05T09:00:00Z', place: 'Voi', note: '', added_by: 'Asha' }],
  };
  const invoice = {
    id: 4, name: 'INV-0004', status: 'unpaid', trip: 3, issued_on: '2026-02-05', due_on: '2026-03-07', paid_on: null, client_name: 'Tea Exports',
    client_contact: '', client_email: '', description: 'Transport from Juja to Embu', currency: 'KES', price: '50000.00', waiting_minutes: 90,
    waiting_rate: '1000.00', waiting_fee: '1500.00', subtotal: '51500.00', tax_percent: '16.00', tax: '8240.00', total: '59740.00',
    notes: 'Pay by bank', company: 'Asha Haulage',
  };
  const tripMoney = {
    price: '50000.00', price_currency: 'KES', usual_currency: 'KES', currencies: ['KES', 'USD'], income: '50000.00', currency: 'KES',
    costs: [{ currency: 'KES', amount: '20500.00' }], profit: '29500.00', problem: null, is_finished: true, has_client: true, can_invoice: true, invoice: null,
    cost_lines: [{ name: 'Fuel', currency: 'KES', amount: '20000.00' }, { name: 'Toll', currency: 'KES', amount: '500.00' }],
    waiting: { over_minutes: 90, rate: '1000.00', currency: 'KES', fee: '1500.00', problem: null, is_running: false, is_missing: false },
    new_invoice: { due_on: '2026-03-07', tax_percent: '16.00', notes: 'Pay by bank' },
  };
  const noLink = { code: null, opened_at: null, answers: [], has_delivery: true, has_signature: true, contact: { phone: '+254 700', email: 'mary@example.com' } };
  const answer = (given) => {
    const pages = { '/invoices/4/link/': noLink, ...given };
    giveTrip(bareTrip);
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => {
      const page = Object.keys(pages).find((end) => url.includes(end));
      return page ? Promise.resolve({ data: pages[page] }) : others(url);
    });
  };
  beforeEach(() => { axios.post.mockReset(); axios.patch.mockReset(); axios.delete.mockReset(); });

  test('a driver adds an expense, and never sees the money', async () => {
    answer({ '/expenses/': expenses, '/money/': tripMoney });
    openAs('driver', '/trips/3');
    fireEvent.change(await screen.findByLabelText('What was it for?'), { target: { value: 'border' } });
    type('Amount', '20.50');
    type('Expense currency', 'USD');
    axios.post.mockResolvedValue({ data: {} });
    clickButton('Add expense');
    expect(await screen.findByText('The expense has been saved.')).toBeInTheDocument();
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual([`${TRIP}/expenses/`, { kind: 'border', amount: '20.50', note: '', currency: 'USD', phone_key: expect.any(String) }]);
    expect(screen.getByLabelText('Amount')).toHaveValue(null);
    expect(screen.queryByText('Only owners see this')).toBeNull();
    expect(axios.get.mock.calls.some(([url]) => url.includes('/money/'))).toBe(false);
  });

  test('the fuel surcharge is ticked, unless the price already counted newer fuel', async () => {
    const fuel = { amount: '3500.00', note: 'Fuel surcharge: diesel was KES 220.00 a litre.', problem: null, was_priced: false, change: '10.0%' };
    answer({ '/expenses/': expenses, '/money/': { ...tripMoney, fuel } });
    openAs('owner', '/trips/3');
    expect(await screen.findByText(/Diesel is 10.0% dearer than agreed/)).toBeInTheDocument();
    clickButton('Make an invoice');
    expect(screen.getByLabelText(/Add the fuel surcharge: KES\s3,500.00/)).toBeChecked();
    axios.post.mockResolvedValue({ data: { id: 4 } });
    clickButton('Create invoice');
    await waitFor(() => expect(axios.post.mock.calls[0][1]).toMatchObject({ include_fuel: true, include_waiting: true }));
    cleanup();
    answer({ '/expenses/': expenses, '/money/': { ...tripMoney, fuel: { ...fuel, was_priced: true } } });
    openAs('owner', '/trips/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Make an invoice' }));
    expect(screen.getByLabelText(/Add the fuel surcharge/)).not.toBeChecked();
    expect(screen.getByText(/could charge the client twice/)).toBeInTheDocument();
  });

  test('an invoice shows how the surcharge was worked out', async () => {
    answer({ '/invoices/4/': { ...invoice, fuel_surcharge: '-900.00', fuel_note: 'Fuel reduction: diesel was KES 180.00 a litre.' } });
    openAs('owner', '/invoices/4');
    const row = within((await screen.findByText(/Fuel reduction: diesel was/)).closest('tr'));
    expect(row.getByText(/-KES\s900.00/)).toBeInTheDocument();
  });

  const comparison = {
    expected: { distance: '100', empty_percent: '100', consumption: '30', fuel_price: '100', road_rate: '10', truck_rate: '', day_rate: '1000', stop_hours: '2', days: '1', extra: '', profit_percent: '15' },
    real: { consumption: '30.5', fuel_price: '125', road_rate: '8', extra: '0', repairs: '700' }, price: '10000.00', currency: 'KES', is_finished: true,
    units: { distance: 'km', volume: 'litre', consumption: 'litres per 100 km', volume_per_gallon: null }, speed: 60, working_hours: 10,
  };

  test('an owner compares the estimate with the real cost', async () => {
    answer({ '/expenses/': expenses, '/money/': tripMoney, '/trips/3/estimate/': comparison });
    openAs('owner', '/trips/3');
    // 60 litres x 100, 2,000 of tolls and a day: 9,000. Really 61 x 125, 1,600 and a day: 10,225.
    expect(await screen.findByText(/It cost about KES\s1,225\.00 more than expected/)).toBeInTheDocument();
    expect(screen.getByText(/you lost about KES\s225\.00\. You expected to keep KES\s1,000\.00/)).toBeInTheDocument();
    const row = (name) => within(screen.getByRole('rowheader', { name }).closest('tr'));
    expect(row(/Fuel price/).getByText('25% more')).toHaveClass('late');
    expect(row(/Fuel use/).getByText('As expected')).toBeInTheDocument();
    expect(row(/Road costs/).getByText('20% less')).toHaveClass('completed');
    expect(row(/Loading/).getByText('A step was missed')).toBeInTheDocument();
    expect(screen.getByText(/KES\s700\.00 of repairs/)).toBeInTheDocument();
  });

  test('the comparison waits for the delivery, and is only there after an estimate', async () => {
    answer({ '/expenses/': expenses, '/money/': tripMoney, '/trips/3/estimate/': { ...comparison, real: {}, is_finished: false } });
    openAs('owner', '/trips/3');
    expect(await screen.findByText(/Once this trip is delivered, you can compare/)).toBeInTheDocument();
    cleanup();
    answer({ '/expenses/': expenses, '/money/': tripMoney, '/trips/3/estimate/': { expected: null } });
    openAs('owner', '/trips/3');
    expect(await screen.findByText(/^KES\s29,500\.00$/)).toBeInTheDocument();
    expect(screen.queryByText(/your estimate|against real cost/i)).toBeNull();
  });

  test('removing an expense asks first', async () => {
    answer({ '/expenses/': expenses });
    openAs('dispatcher', '/trips/3');
    axios.delete.mockResolvedValue({ data: {} });
    window.confirm = jest.fn(() => false);
    const button = await screen.findByRole('button', { name: /Remove Toll/ });
    fireEvent.click(button);
    expect(axios.delete).not.toHaveBeenCalled();
    window.confirm.mockReturnValue(true);
    fireEvent.click(button);
    expect(await screen.findByText('The expense has been removed.')).toBeInTheDocument();
    expect(axios.delete.mock.calls[0][0]).toBe(`${TRIP}/expenses/9/`);
  });

  test('an owner sees the profit and makes an invoice with the waiting fee', async () => {
    answer({ '/expenses/': expenses, '/money/': tripMoney, '/invoices/4/': invoice });
    openAs('owner', '/trips/3');
    expect(await screen.findByText(/^KES\s29,500\.00$/)).toBeInTheDocument();
    expect(screen.getByText(/Waiting to charge: 1h 30m, KES\s1,500\.00/)).toBeInTheDocument();
    clickButton('Make an invoice');
    expect(screen.getByLabelText(/Add the waiting fee/)).toBeChecked();
    axios.post.mockResolvedValue({ data: { id: 4 } });
    clickButton('Create invoice');
    await expectPath('/invoices/4');
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual([`${TRIP}/invoice/`, { due_on: '2026-03-07', tax_percent: '16.00', notes: 'Pay by bank', include_waiting: true, include_fuel: false }]);
    expect(await screen.findByRole('row', { name: /Total to pay KES\s59,740\.00/ })).toBeInTheDocument();
    expect(screen.getByText(/1h 30m at KES\s1,000\.00 an hour/)).toBeInTheDocument();
  });

  test('a refused price shows why', async () => {
    answer({ '/money/': { ...tripMoney, price: null, price_currency: '', income: null, profit: null, problem: 'no_price', can_invoice: false } });
    openAs('owner', '/trips/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Set the price' }));
    type('Price the client pays, without tax', '-5');
    axios.patch.mockRejectedValueOnce({ response: { status: 400, data: { price: ['Too low.'] } } });
    clickButton('Save price');
    expect(await screen.findByText('Too low.')).toBeInTheDocument();
    expect(axios.patch.mock.calls[0].slice(0, 2)).toEqual([`${TRIP}/money/`, { price: '-5', currency: 'KES' }]);
  });

  test('an invoice is marked as paid', async () => {
    answer({ '/invoices/4/': invoice });
    openAs('owner', '/invoices/4');
    axios.patch.mockResolvedValue({ data: { ...invoice, status: 'paid', paid_on: '2026-02-06' } });
    fireEvent.change(await screen.findByLabelText('The money came on'), { target: { value: '2026-02-06' } });
    clickButton('Mark as paid');
    expect(await screen.findByText('Paid on Feb 6, 2026')).toBeInTheDocument();
    expect(axios.patch.mock.calls[0][1]).toEqual({ action: 'paid', paid_on: '2026-02-06' });
    expect(screen.queryByRole('button', { name: 'Cancel this invoice' })).toBeNull();
  });

  const question = {
    id: 8, kind: 'wrong', about: 'waiting', about_name: 'The waiting time', name: 'Mary', note: 'Our gate was open.', created_at: '2026-02-06T08:00:00Z', reply: '', closed_at: null,
  };
  const bill = {
    invoice, pickup: 'Juja', drop_off: 'Embu', truck: 'KDA 123A', cargo: [{ description: 'Tea', quantity: 1200 }], can_answer: true, answers: [],
    about: [['price', 'The price'], ['waiting', 'The waiting time']],
    delivery: { receiver_name: 'Peter', happened_at: '2026-02-05T14:00:00Z', signature: [[[1, 2], [3, 4]]] },
    stops: [{
      stop: 'pickup', planned_at: '2026-02-05T08:00:00Z', arrived_at: '2026-02-05T08:00:00Z', ended_at: '2026-02-05T11:30:00Z',
      free_minutes: 120, waited_minutes: 210, over_minutes: 90,
    }],
  };

  test('an owner makes, sends and switches off the client link', async () => {
    answer({ '/invoices/4/': invoice });
    openAs('owner', '/invoices/4');
    axios.post.mockResolvedValue({ data: { ...noLink, code: 'abc', has_signature: false } });
    fireEvent.click(await screen.findByRole('button', { name: 'Create a private link' }));
    expect(await screen.findByLabelText(/Private link/)).toHaveValue('http://localhost/bill#abc');
    expect(screen.getByText(/has no signature, and the client will see that/)).toBeInTheDocument();
    expect(screen.getByText('Nobody has opened it yet.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open in WhatsApp' }).getAttribute('href')).toContain(encodeURIComponent('/bill#abc'));
    window.confirm = jest.fn(() => true);
    axios.delete.mockResolvedValue({ data: noLink });
    clickButton('Switch the link off');
    expect(await screen.findByText(/The old one no longer works/)).toBeInTheDocument();
    expect(axios.delete.mock.calls[0][0]).toBe('http://localhost:8000/api/invoices/4/link/');
  });

  test('an owner answers a question about an invoice', async () => {
    answer({ '/invoices/4/link/': { ...noLink, answers: [question] }, '/invoices/4/': invoice });
    openAs('owner', '/invoices/4');
    fireEvent.change(await screen.findByLabelText('Your answer'), { target: { value: 'It waited.' } });
    axios.post.mockResolvedValue({ data: { ...noLink, answers: [{ ...question, reply: 'It waited.', closed_at: '2026-02-06T09:00:00Z' }] } });
    clickButton('Send this answer');
    expect(await screen.findByText(/Asha Haulage answered on/)).toBeInTheDocument();
    expect(screen.getByText('It waited.')).toHaveClass('invoice-notes');
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual(['http://localhost:8000/api/invoices/4/reply/', { answer: 8, reply: 'It waited.' }]);
    expect(screen.queryByLabelText('Your answer')).toBeNull();
  });

  test('a client sees the bill with its proof, and agrees', async () => {
    axios.post.mockResolvedValue({ data: bill });
    openAs(null, '/bill#abc');
    expect(await screen.findByRole('heading', { name: 'Invoice INV-0004' })).toBeInTheDocument();
    expect(axios.post).toHaveBeenCalledWith('http://localhost:8000/api/bill/', { code: 'abc' });
    expect(screen.getByRole('img', { name: 'Signature of Peter' })).toBeInTheDocument();
    expect(screen.getByText('3h 30m, 1h 30m over the free time')).toBeInTheDocument();
    type('Your name', 'Mary');
    axios.post.mockResolvedValue({ data: { ...bill, answers: [{ ...question, kind: 'right', about: '', note: '' }] } });
    clickButton('Yes, it looks right');
    expect(await screen.findByText('Mary: this looks right')).toBeInTheDocument();
    expect(axios.post.mock.calls[1]).toEqual(['http://localhost:8000/api/bill/answer/', { code: 'abc', kind: 'right', name: 'Mary' }]);
    clickButton('I found something wrong');
    expect(screen.getByLabelText('What is wrong?')).toBeInTheDocument();
  });

  test('a client says what is wrong, and sees the reason if it is refused', async () => {
    axios.post.mockResolvedValue({ data: bill });
    openAs(null, '/bill#abc');
    fireEvent.click(await screen.findByRole('button', { name: 'Something is wrong' }));
    type('Your name', 'Mary');
    type('What is it about?', 'waiting');
    type('What is wrong?', 'Our gate was open.');
    axios.post.mockRejectedValueOnce({ response: { status: 400, data: { note: ['Too long.'] } } });
    clickButton('Send your question');
    expect(await screen.findByText('Too long.')).toBeInTheDocument();
    axios.post.mockResolvedValue({ data: { ...bill, answers: [question] } });
    clickButton('Send your question');
    expect(await screen.findByText(/Your question is waiting for an answer/)).toBeInTheDocument();
    expect(axios.post.mock.calls[2][1]).toEqual({ code: 'abc', kind: 'wrong', name: 'Mary', about: 'waiting', note: 'Our gate was open.' });
    expect(screen.queryByRole('button', { name: 'Something is wrong' })).toBeNull();
  });

  test('a cancelled invoice can be read but not answered', async () => {
    axios.post.mockResolvedValue({ data: { ...bill, invoice: { ...invoice, status: 'cancelled' }, can_answer: false, delivery: null, stops: [] } });
    openAs(null, '/bill#abc');
    expect(await screen.findByText('This invoice was cancelled. Please do not pay it.')).toBeInTheDocument();
    expect(screen.getByText(/No delivery was recorded/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Your name')).toBeNull();
  });

  test('the money page puts losses first and says what is not counted', async () => {
    const line = { name: 'KDA 123A', currency: 'KES', trips: 2, income: '100', costs: '150', profit: '-50' };
    answer({ '/api/money/': {
      days: 30, totals: [line], losing: 1, counted: 2, no_price: 1, other_currency: 0, no_costs: 0, trucks: [line], clients: [line],
      trips: [{ id: 3, truck: 'KDA 123A', client: 'Tea', driver: 'Asha', currency: 'KES', income: '100', profit: '-50', has_costs: true, finished: '2026-02-05T09:00:00Z', pickup: 'Juja', drop_off: 'Embu' }],
      owed: [{ currency: 'KES', unpaid: '900', overdue: '400' }],
    } });
    openAs('owner', '/money');
    expect(await screen.findByText('Trips, losses first (1 lost money)')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Juja to Embu' }).closest('li')).toHaveTextContent('Loss');
    expect(screen.getByText(/1 trip has no price/)).toBeInTheDocument();
    expect(screen.getByText(/Overdue: KES\s400\.00/)).toBeInTheDocument();
  });
});

describe('dock appointments', () => {
  const API = 'http://localhost:8000/api';
  const at = (time) => new Date(`2030-01-02T${time}`).toISOString(); // without a Z, so it is local in every time zone
  const slot = { id: 1, starts_at: at('09:00'), ends_at: at('10:00'), reference: 'A1', dock: 'Dock 3', state: 'on_time', at: at('08:40'), off_plan: false, same_time: [] };
  const stop = { stop: 'drop_off', place: 'Tea Depot', phone: '', needs_booking: true, how_to_book: 'Call the dock', planned_at: at('09:30'), can_change: true, slot: null, earlier: [] };
  const serve = (stops, list = { slots: [], to_book: [], has_places: true }) => {
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => {
      if (url === `${API}/trips/3/slots/`) return Promise.resolve({ data: { stops: stops() } });
      if (url === `${API}/office/slots/`) return Promise.resolve({ data: list });
      return others(url);
    });
  };

  test('the office books a slot on the trip, and hears why one is refused', async () => {
    let stops = [stop];
    giveTrip(bareTrip);
    serve(() => stops);
    openAs('dispatcher', '/trips/3');
    expect(await screen.findByText(/Trucks need a slot here, and none is booked/)).toBeInTheDocument();
    clickButton('Add a slot at the drop-off');
    expect(screen.getByLabelText('Slot starts')).toHaveValue('2030-01-02T09:30'); // the planned time, for an hour
    fireEvent.change(screen.getByLabelText('Slot starts'), { target: { value: '2030-01-02T09:00' } });
    expect(screen.getByLabelText('Slot ends')).toHaveValue('2030-01-02T10:00');
    fireEvent.change(screen.getByLabelText('Booking number'), { target: { value: 'A1' } });
    axios.post.mockRejectedValueOnce({ response: { status: 400, data: { ends_at: ['This time has passed.'] } } });
    clickButton('Save the slot');
    expect(await screen.findByText('This time has passed.')).toBeInTheDocument();
    axios.post.mockResolvedValueOnce({ data: {} });
    stops = [{ ...stop, slot }];
    clickButton('Save the slot');
    expect(await screen.findByText('The slot is saved, and the driver can see it.')).toBeInTheDocument();
    expect(axios.post.mock.calls[1].slice(0, 2)).toEqual([`${API}/trips/3/slots/`, { stop: 'drop_off', starts_at: at('09:00'), ends_at: at('10:00'), reference: 'A1', dock: '' }]);
    expect(await screen.findByText('On time')).toBeInTheDocument();
    expect(screen.getByText(/Dock 3. Booking number A1. Expected/)).toBeInTheDocument();
  });

  test('a slot shows what to check, what it was before, and can be removed', async () => {
    giveTrip(bareTrip);
    serve(() => [{ ...stop, slot: { ...slot, state: 'will_miss', off_plan: true, same_time: [8] }, earlier: [{ ...slot, id: 0 }] }]);
    openAs('owner', '/trips/3');
    expect(await screen.findByText('Will miss it')).toBeInTheDocument();
    expect(screen.getByText(/which does not fit this slot/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'trip 8' })).toHaveAttribute('href', '/trips/8');
    expect(screen.getByText('1 earlier slot')).toBeInTheDocument();
    window.confirm = jest.fn(() => true);
    axios.delete.mockResolvedValueOnce({ data: {} });
    clickButton('Remove the drop-off slot');
    expect(await screen.findByText('The slot was removed.')).toBeInTheDocument();
    expect(axios.delete.mock.calls[0][0]).toBe(`${API}/trips/3/slots/`);
    expect(axios.delete.mock.calls[0][1].data).toEqual({ stop: 'drop_off' });
  });

  test('a driver sees the slot, and cannot change it', async () => {
    giveTrip(bareTrip);
    serve(() => [{ ...stop, can_change: false, how_to_book: '', slot }]);
    openAs('driver', '/trips/3');
    expect(await screen.findByRole('heading', { name: 'Dock appointments' })).toBeInTheDocument();
    expect(screen.getByText('On time')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /the drop-off slot/ })).toBeNull();
  });

  test('the page shows every slot by day, and the trips that need one', async () => {
    const line = { stop: 'drop_off', place: 'Tea Depot', truck: 'KDA 123A', driver: 'Asha Test', client: 'Tea Exports', pickup: 'Juja', drop_off: 'Embu' };
    serve(() => [], { slots: [{ ...line, ...slot, trip: 3 }], to_book: [{ ...line, trip: 4, planned_at: at('12:00') }], has_places: true });
    openAs('dispatcher', '/slots');
    expect(await screen.findByRole('heading', { name: 'Still to book (1)' })).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: /Tea Depot: Juja to Embu/ }).map((link) => link.getAttribute('href'))).toEqual(['/trips/4', '/trips/3']);
    expect(screen.getByRole('link', { name: /Dock 3, A1.*On time/ })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Dock appointments' })).toHaveAttribute('aria-current', 'page');
  });

  test('without places it says where to start', async () => {
    serve(() => [], { slots: [], to_book: [], has_places: false });
    openAs('owner', '/slots');
    expect(await screen.findByText(/First save the places you load and deliver at/)).toBeInTheDocument();
  });
});

describe('warehouses', () => {
  const API = 'http://localhost:8000/api/warehouses/';
  const depot = {
    id: 5, name: 'Tea Depot', kind: 'warehouse', kind_name: 'Warehouse', address: 'Lunga Lunga Road', phone: '+254 700 111', hours: '7:00 to 18:00', directions: 'Second gate',
    has_parking: true, has_toilet: null, lat: -1.3, lng: 36.9, photos: [], is_closed: false, client: null, client_name: '', town: 'Nairobi', trips: 2,
  };
  const inWorld = { id: 9, lat: -1.31, lng: 36.85, kind: 'logistics', name: 'Container Depot' };
  beforeEach(() => {
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => {
      if (url.startsWith(`${API}world/`)) return Promise.resolve({ data: [inWorld] });
      if (url.startsWith(`${API}find/`)) return Promise.resolve({ data: [{ ...inWorld, place: 'Nairobi' }] });
      if (url === API) return Promise.resolve({ data: { kinds: [['warehouse', 'Warehouse'], ['port', 'Port']], places: [depot] } });
      if (url.endsWith('/office/clients/')) return Promise.resolve({ data: [{ id: 7, company_name: 'Tea Exports' }] });
      if (url.endsWith('/office/drivers/')) return Promise.resolve({ data: { drivers: [{ id: 1, name: 'Asha Test', can_drive: true }], without_profile: [] } });
      if (url.endsWith('/office/vehicles/')) return Promise.resolve({ data: [] });
      return others(url);
    });
  });
  const pressMap = (point) => act(() => { theMap().handlers.click({ lngLat: { wrap: () => point } }); });

  test('the office adds a place by pressing its gate on the map', async () => {
    axios.post.mockResolvedValue({ data: { ...depot, id: 6, name: 'Port Store' } });
    openAs('dispatcher', '/warehouses');
    expect(await screen.findByRole('button', { name: /Tea Depot.*Nairobi.*2 trips/ })).toBeInTheDocument();
    await waitFor(() => expect(onMap('warehouses').map(({ properties }) => [properties.name, properties.isMine])).toEqual([['Tea Depot', true]]));
    clickButton('Add a place');
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Port Store' } });
    clickButton('Save');
    expect(await screen.findByText(/Press the gate on the map, or type/)).toBeInTheDocument();
    expect(axios.post).not.toHaveBeenCalled();
    pressMap({ lat: -4.05, lng: 39.65 });
    expect(screen.getByLabelText('Where the trucks go in')).toHaveValue('-4.050000, 39.650000');
    expect(onMap('pin')).toHaveLength(1);
    fireEvent.change(screen.getByLabelText('Truck parking'), { target: { value: 'false' } });
    expect(screen.queryByLabelText('How to book')).toBeNull();
    fireEvent.click(screen.getByLabelText('Trucks need a time slot here'));
    fireEvent.change(screen.getByLabelText('How to book'), { target: { value: 'Call first' } });
    clickButton('Save');
    expect(await screen.findByText('Port Store is saved.')).toBeInTheDocument();
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual([API, expect.objectContaining({ name: 'Port Store', lat: -4.05, lng: 39.65, has_parking: false, has_toilet: null, client: null, needs_booking: true, how_to_book: 'Call first' })]);
  });

  test("a warehouse of the world can be found and added to the company's places", async () => {
    openAs('owner', '/warehouses');
    fireEvent.change(await screen.findByLabelText('Find a warehouse by name'), { target: { value: 'container' } });
    clickButton('Search');
    fireEvent.click(await screen.findByRole('button', { name: /Container Depot/ }));
    expect(axios.get.mock.calls.some(([url]) => url === `${API}find/?q=container&lat=-1.3&lng=36.9`)).toBe(true); // near their own place
    fireEvent.click(await screen.findByRole('button', { name: 'Add to our places' }));
    expect(screen.getByLabelText('Name')).toHaveValue('Container Depot');
    expect(screen.getByLabelText('Where the trucks go in')).toHaveValue('-1.310000, 36.850000');
  });

  test('changing a place, with the reason when Django refuses it', async () => {
    openAs('owner', '/warehouses');
    fireEvent.click(await screen.findByRole('button', { name: 'Change Tea Depot' }));
    expect(screen.queryByRole('button', { name: 'Remove' })).not.toBeInTheDocument(); // trips have used it
    axios.patch.mockRejectedValueOnce({ response: { status: 400, data: { name: ['You already have a place with this name.'] } } });
    clickButton('Save');
    expect(await screen.findByText('You already have a place with this name.')).toBeInTheDocument();
    axios.patch.mockResolvedValueOnce({ data: { ...depot, is_closed: true } });
    fireEvent.click(screen.getByLabelText('Not used any more'));
    clickButton('Save');
    expect(await screen.findByText('Tea Depot is saved.')).toBeInTheDocument();
    expect(axios.patch.mock.calls[1].slice(0, 2)).toEqual([`${API}5/`, expect.objectContaining({ is_closed: true, lat: -1.3, lng: 36.9 })]);
  });

  test('a trip is planned from gate to gate, without choosing towns', async () => {
    openAs('dispatcher', '/trips/new');
    fireEvent.change(await screen.findByLabelText('Pickup at one of your places'), { target: { value: '5' } });
    expect(screen.queryByLabelText('Pickup town')).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Drop-off at one of your places'), { target: { value: '5' } });
    await waitFor(() => expect(axios.get.mock.calls.some(([url]) => url.includes('/office/road/?start_site=5&end_site=5'))).toBe(true));
  });

  test('a driver sees the gate, and photos only load when asked for', async () => {
    giveTrip({ ...bareTrip, pickup_site: { ...depot, photos: [1, 2] }, drop_off_site: null });
    openAs('driver', '/trips/3');
    const gate = (await screen.findByRole('heading', { name: 'At the gate' })).closest('section');
    expect(gate).toHaveTextContent('Pickup: Tea Depot');
    expect(gate).toHaveTextContent('Second gate');
    expect(within(gate).getByRole('link', { name: 'Call +254 700 111' })).toHaveAttribute('href', 'tel:+254700111');
    expect(axios.get.mock.calls.some(([url]) => url.includes('/photos/'))).toBe(false);
    fireEvent.click(within(gate).getByRole('button', { name: 'See 2 photos' }));
    expect(axios.get.mock.calls.filter(([url]) => url.includes('/warehouses/photos/'))).toHaveLength(2);
  });
});

describe('client statements', () => {
  const API = 'http://localhost:8000/api/statements/';
  const kes = {
    currency: 'KES', opening: '500.00', invoiced: '1350.00', paid: '500.00', cancelled: '50.00', closing: '1300.00', overdue: '1100.00', owed_today: '1100.00',
    lines: [{ id: 1, date: '2026-01-05', kind: 'payment', invoice: 'INV-0001', amount: '-500.00', balance: '0.00' }, { id: 2, date: '2026-01-06', kind: 'invoice', invoice: 'INV-0002', amount: '1100.00', balance: '1100.00' }],
    open: [
      { id: 2, invoice: 'INV-0002', due_on: '2026-01-20', amount: '1100.00', days_late: 11, paid_since: null, cancelled_since: null },
      { id: 3, invoice: 'INV-0003', due_on: '2026-02-20', amount: '200.00', days_late: 0, paid_since: '2026-02-02', cancelled_since: null },
    ],
  };
  const statement = {
    company: 'Asha Haulage', client: 'Tea Exports', contact_person: 'Mary', month: '2026-01', made_on: '2026-02-05', is_so_far: false, currencies: [kes],
    proofs: [{
      id: 2, invoice: 'INV-0002', total: '1100.00', currency: 'KES', is_cancelled: false, pickup: 'Juja', drop_off: 'Embu', truck: 'KDA 123A', cargo: [{ description: 'Tea', quantity: 40 }],
      delivered_at: '2026-01-06T09:00:00Z', receiver_name: 'Peter', is_signed: true, waited_minutes: 210, charged_minutes: 90, waiting_fee: '100.00', code: 'bill-code',
    }],
  };
  const mine = { ...statement, not_billed: [], link: null, contact: { email: 'mary@example.com', phone: '+254 700' } };
  const answer = (path, data) => {
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.startsWith(`${API}${path}`) ? Promise.resolve({ data }) : others(url)));
  };

  test('an owner sees every client of a month, and chooses another month', async () => {
    const list = { month: '2026-01', months: ['2026-02', '2026-01'], is_so_far: false, without_client: 1, clients: [{ id: 7, client: 'Tea Exports', currencies: [kes], link: { opened_at: null } }] };
    answer('', list);
    openAs('owner', '/statements?month=2026-01');
    const row = await screen.findByRole('link', { name: /Tea Exports/ });
    expect(row).toHaveAttribute('href', '/statements/7/2026-01');
    expect(row).toHaveTextContent(/KES\s1,300\.00.*KES\s1,100\.00 overdue/);
    expect(row).toHaveTextContent('Link made, not opened yet');
    expect(screen.getByText(/1 invoice is for a client you removed/)).toBeInTheDocument();
    answer('', { ...list, month: '2026-02', clients: [], without_client: 0 });
    fireEvent.change(screen.getByLabelText('Month'), { target: { value: '2026-02' } });
    expect(await screen.findByText(/nobody owed you anything/)).toBeInTheDocument();
    expect(axios.get.mock.calls.some(([url]) => url === `${API}?month=2026-02`)).toBe(true);
  });

  test('an owner reads a statement, shares it and switches it off', async () => {
    answer('7/', { ...mine, not_billed: [{ id: 9, pickup: 'Voi', drop_off: 'Embu', drop_off_time: '2026-01-20T09:00:00Z' }] });
    openAs('owner', '/statements/7/2026-01');
    expect(await screen.findByRole('heading', { name: 'Statement for Tea Exports', level: 1 })).toBeInTheDocument();
    expect(screen.getByText('Owed at the end of the month').nextSibling).toHaveTextContent(/KES\s1,300\.00/);
    expect(screen.getByText('11 days late')).toBeInTheDocument();
    expect(screen.getByText('Paid on Feb 2, 2026')).toBeInTheDocument();
    expect(screen.getByText('Truck waited 3h 30m')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'INV-0002' })).toHaveAttribute('href', '/invoices/2');
    expect(screen.getByRole('heading', { name: '1 delivered trip has no invoice' })).toBeInTheDocument();
    axios.post.mockResolvedValue({ data: { ...mine, link: { code: 'abc', opened_at: null, works_until: '2026-05-05T09:00:00Z' } } });
    clickButton('Create a private link');
    expect(await screen.findByLabelText(/Private link/)).toHaveValue('http://localhost/statement#abc');
    expect(screen.getByRole('link', { name: 'Open in WhatsApp' }).getAttribute('href')).toContain(encodeURIComponent('/statement#abc'));
    expect(axios.post.mock.calls[0][0]).toBe(`${API}7/2026-01/`);
    window.confirm = jest.fn(() => true);
    axios.delete.mockResolvedValue({ data: mine });
    clickButton('Switch the link off');
    expect(await screen.findByText(/The old one no longer works/)).toBeInTheDocument();
  });

  test('a client opens a statement without an account', async () => {
    axios.post.mockResolvedValue({ data: statement });
    openAs(null, '/statement#abc');
    expect(await screen.findByRole('heading', { name: 'Statement for Tea Exports' })).toBeInTheDocument();
    expect(axios.post).toHaveBeenCalledWith('http://localhost:8000/api/statement/', { code: 'abc' });
    expect(screen.getByRole('link', { name: 'INV-0002' })).toHaveAttribute('href', '/bill#bill-code');
    expect(screen.getByText(/You can't pay on this page/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Create a private link' })).toBeNull();
  });

  test('a month with nothing in it, and the month that is not over', async () => {
    answer('7/', { ...mine, currencies: [], proofs: [] });
    openAs('owner', '/statements/7/2026-01');
    expect(await screen.findByText(/nothing was owed/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Create a private link' })).toBeDisabled();
    cleanup();
    axios.post.mockResolvedValue({ data: { ...statement, is_so_far: true } });
    openAs(null, '/statement#abc');
    expect(await screen.findByText('January 2026, so far')).toBeInTheDocument();
    expect(screen.getByText('Owed now')).toBeInTheDocument();
  });
});

describe('demo and free trial', () => {
  const demoPlan = { is_demo: true, can_change: true, ends_at: '2026-02-06T12:00:00Z', days_left: 1 };
  const trialPlan = { is_demo: false, can_change: true, ends_at: '2026-02-06T12:00:00Z', days_left: 5 };
  const withPlan = (plan) => {
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => (url.endsWith('/plan/') ? Promise.resolve({ data: plan }) : others(url)));
  };

  test('a visitor starts a demo without an account, then changes seats', async () => {
    withPlan(demoPlan);
    openAs(null, '/demo');
    fireEvent.click(screen.getByRole('radio', { name: /USA/ }));
    axios.post.mockResolvedValueOnce({ data: { token: 'demo-1', username: 'Dana', role: 'owner', company: 'Lone Star' } });
    clickButton('Start as owner');
    await expectPath(ADMIN_HOME);
    expect(axios.post).toHaveBeenCalledWith(expect.stringMatching(/\/demo\/$/), { role: 'owner', country: 'US' });
    expect(localStorage.getItem('token')).toBe('demo-1');

    axios.post.mockResolvedValueOnce({ data: { token: 'demo-2', username: 'Casey', role: 'driver', company: 'Lone Star' } });
    fireEvent.click(await screen.findByRole('button', { name: 'Driver' }));
    await expectPath(DRIVER_HOME);
    expect(localStorage.getItem('token')).toBe('demo-2');
    expect(await screen.findByRole('button', { name: 'Driver' })).toHaveAttribute('aria-pressed', 'true');
  });

  test('creating an account leaves the demo first', async () => {
    withPlan(demoPlan);
    openAs('owner', ADMIN_HOME);
    fireEvent.click(await screen.findByRole('button', { name: 'Create your account' }));
    await expectPath('/signup');
    expect(localStorage.getItem('token')).toBeNull();
  });

  test('a demo that will not start says why', async () => {
    openAs(null, '/demo');
    axios.post.mockRejectedValueOnce({ response: { status: 429, data: { detail: 'Try again in an hour.' } } });
    clickButton('Start as driver');
    expect(await screen.findByText('Try again in an hour.')).toBeInTheDocument();
  });

  test('owners see the days left, and drivers do not', async () => {
    withPlan(trialPlan);
    openAs('owner', ADMIN_HOME);
    expect(await screen.findByText(/5 days left/)).toBeInTheDocument();
    cleanup();
    openAs('driver', DRIVER_HOME);
    await screen.findByRole('link', { name: 'No unread notifications' });
    await act(async () => {});
    expect(screen.queryByText(/days left/)).not.toBeInTheDocument();
  });

  test.each(['owner', 'driver'])('after the trial a %s is told that nothing can be changed', async (role) => {
    withPlan({ ...trialPlan, can_change: false, days_left: 0 });
    openAs(role, '/');
    expect(await screen.findByText(/free trial has ended/)).toBeInTheDocument();
    expect(screen.queryAllByRole('link', { name: 'Talk to us to continue' })).toHaveLength(role === 'owner' ? 1 : 0);
  });

  test('a paid company sees nothing about trials', async () => {
    withPlan({ is_demo: false, can_change: true, ends_at: null, days_left: null });
    openAs('owner', ADMIN_HOME);
    await screen.findByRole('link', { name: 'No unread notifications' });
    await act(async () => {});
    expect(screen.queryByText(/free trial/i)).not.toBeInTheDocument();
  });
});

describe('public pages', () => {
  test.each([[null], ['driver'], ['owner']])('%s can open About', async (role) => {
    openAs(role, '/about');
    expect(await screen.findByRole('heading', { name: 'About Reliant Carriers' })).toBeInTheDocument();
  });

  test.each([[null], ['driver'], ['owner']])('%s can open Contact', async (role) => {
    openAs(role, '/contact');
    expect(await screen.findByRole('heading', { name: 'Contact' })).toBeInTheDocument();
  });

  test('a visitor can send a message, and is told if it fails', async () => {
    const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
    openAs(null, '/contact');
    type('Your name', 'Asha');
    type('Your email', 'asha@example.com');
    type('Message', 'Do you serve Kisumu?');
    expect(screen.getByLabelText('Company (optional)')).not.toBeRequired();
    axios.post.mockRejectedValueOnce({ response: { status: 503, data: { detail: 'We could not send your message.' } } });
    clickButton('Send message');
    expect(await screen.findByText('We could not send your message.')).toBeInTheDocument();
    expect(screen.getByLabelText('Message')).toHaveValue('Do you serve Kisumu?'); // nothing typed is lost
    axios.post.mockResolvedValueOnce({ data: { message: 'Thank you.' } });
    clickButton('Send message');
    expect(await screen.findByText('Thank you.')).toBeInTheDocument();
    expect(axios.post).toHaveBeenLastCalledWith('http://localhost:8000/api/contact/', {
      name: 'Asha', company: '', email: 'asha@example.com', message: 'Do you serve Kisumu?',
    });
  });

  test('menu links work', async () => {
    openAs(null, '/');
    clickLink('About');
    await expectPath('/about');
    clickLink('Contact Us');
    await expectPath('/contact');
    clickLink('Features');
    await expectPath('/features');
  });

  test('landing page links work', async () => {
    openAs(null, '/');
    clickLink('About Us');
    await expectPath('/about');
    clickLink('Home');
    await expectPath('/');
    clickLink('Get Started');
    await expectPath('/signup');
  });

  const publicPages = [
    '/', '/about', '/contact', '/features', '/how-it-works', '/who-its-for', '/countries', '/free-trial', '/security', '/faq',
    ...features.map(({ slug }) => `/features/${slug}`),
  ];

  // Logged in people opening / go to their own home instead
  test.each(publicPages.slice(1))('%s opens for visitors and for people logged in, with its own title', async (path) => {
    openAs(null, path);
    await expectPath(path);
    const title = document.title;
    expect(title).toMatch(/ \| Reliant Carriers$/);
    expect(title.length).toBeLessThan(75);
    cleanup();
    openAs('driver', path);
    await expectPath(path);
    expect(document.title).toBe(title);
  });

  test('every link on the public pages goes to a page that exists', () => {
    const known = [...publicPages, '/demo', '/login', '/signup'];
    publicPages.forEach((path) => {
      openAs(null, path);
      screen.getAllByRole('link').map((link) => link.getAttribute('href')).filter((to) => to.startsWith('/'))
        .forEach((to) => expect(known).toContain(to));
      cleanup();
    });
  });

  test('an unknown feature goes to the list of features', async () => {
    openAs(null, '/features/teleport');
    await expectPath('/features');
  });

  test('the country check says what is and is not included', async () => {
    axios.get.mockResolvedValue({ data: [
      { code: 'US', name: 'United States', hours_rules: 'USA', distance: 'miles', volume: 'US gallons', can_check: false },
      { code: 'UG', name: 'Uganda', hours_rules: null, distance: 'km', volume: 'litres', can_check: false },
    ] });
    openAs(null, '/countries');
    const choose = (code) => fireEvent.change(screen.getByLabelText(/Where are your trucks/), { target: { value: code } });
    await screen.findByRole('option', { name: 'Uganda' });
    choose('US');
    expect(screen.getByText(/standard limits for USA/)).toBeInTheDocument();
    expect(screen.getByText('Distances in miles, fuel in US gallons')).toBeInTheDocument();
    choose('UG');
    expect(screen.getByText(/Driving time left is not available yet/)).toBeInTheDocument();
  });

  test('the country check says when the list cannot load', async () => {
    axios.get.mockRejectedValue(new Error('Network Error'));
    openAs(null, '/countries');
    expect(await screen.findByText(/could not load the list of countries/)).toBeInTheDocument();
  });

  test('on phones the menu opens, and closes after choosing a page', async () => {
    openAs(null, '/');
    clickButton('Menu');
    expect(screen.getByRole('button', { name: 'Close' })).toHaveAttribute('aria-expanded', 'true');
    clickLink('About');
    await expectPath('/about');
    expect(screen.getByRole('button', { name: 'Menu' })).toHaveAttribute('aria-expanded', 'false');
  });

  test.each([...publicPages, '/demo'])('%s has one main heading, and never skips a level', (path) => {
    openAs(null, path);
    const levels = screen.getAllByRole('heading').map((heading) => Number(heading.tagName[1]));
    expect(levels[0]).toBe(1);
    expect(levels.filter((level) => level === 1)).toHaveLength(1);
    levels.slice(1).forEach((level, i) => expect(level - levels[i]).toBeLessThanOrEqual(1));
  });

  test('each page has its own title and description for search engines', async () => {
    document.head.innerHTML = '<meta name="description" content="">';
    openAs(null, '/');
    expect(document.title).toBe('Trucking Management Software | Reliant Carriers');
    clickLink('Contact Us');
    await waitFor(() => expect(document.title).toBe('Contact Us | Reliant Carriers'));
    expect(document.querySelector('meta[name="description"]').content).toMatch(/Nairobi/);
  });
});

describe('maintenance', () => {
  const parts = [['brakes', 'Brakes'], ['other', 'Something else']];
  const safeties = [['safe', 'Safe to drive, but needs a repair'], ['unsure', 'Not sure, someone should check it'], ['unsafe', 'Not safe, or it does not move']];
  const problem = {
    id: 7, part: 'Brakes', safety: 'unsure', safety_text: 'Not sure, someone should check it', is_unsafe: false, note: 'Soft pedal', place: 'Voi', reported_by: 'Asha',
    reported_at: '2026-02-05T09:00:00Z', sent_at: null, held_by: null, closed_at: null, closed_by: null, repair: null, outcome: '', trip: 3,
  };
  const plan = { id: 4, name: 'Oil', status: 'expired', due: '300 km over', last_on: '2025-12-01', every: 10000, every_months: null, starts_on: '2025-12-01', start_odometer: 100000 };
  const truck = {
    id: 5, name: 'KDA 123A', model: 'Scania R450', trip: 3, status: 'expired', off_road: '', unit: 'km', odometer: 110300, read_on: '2026-02-01', per_week: 700, problems: [problem], services: [plan],
  };
  const full = {
    ...truck, currencies: ['KES', 'USD'], currency: 'KES', today: '2026-02-05', totals: [{ currency: 'KES', amount: '7000.00' }], ended: [], history_total: 2,
    history: [
      { id: 9, done_on: '2025-12-01', work: 'New oil', workshop: 'Quick Fix', cost: '5000.00', currency: 'KES', odometer: 100000, added_by: 'Ben', trip: null, finished: ['Oil'] },
      { id: null, done_on: '2025-11-01', work: 'Puncture', workshop: 'Voi', cost: '2000.00', currency: 'KES', odometer: null, added_by: 'Asha', trip: 2, finished: [] },
    ],
  };
  const list = { trucks: [truck, { ...truck, id: 6, name: 'KDB 2', status: '', problems: [], services: [], trip: null }], parts, safeties, counts: { off_road: 0, problems: 1, overdue: 1, soon: 0 } };
  const mine = { parts, safeties, trucks: [{ id: 5, name: 'KDA 123A', model: 'Scania R450', is_current: true, problems: [] }], ended: [] };

  const serve = (answers) => {
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => {
      const found = Object.entries(answers).find(([end]) => url.endsWith(end));
      return found ? Promise.resolve({ data: found[1] }) : others(url);
    });
  };
  const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

  test('a driver reports a problem and is told not to drive', async () => {
    axios.post.mockResolvedValue({ data: mine });
    serve({ '/api/truck/': mine });
    openAs('driver', '/maintenance');
    fireEvent.change(await screen.findByLabelText('What is wrong?'), { target: { value: 'brakes' } });
    clickButton('Report the problem');
    expect(await screen.findByText('Choose if the truck is safe to drive.')).toBeInTheDocument();
    expect(axios.post).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText('Not safe, or it does not move'));
    clickButton('Report the problem');
    expect(await screen.findByText(/Do not drive this truck until it is repaired or checked/)).toBeInTheDocument();
    const [url, sent] = axios.post.mock.calls[0];
    expect(url).toMatch('/api/truck/');
    expect(sent).toMatchObject({ truck: 5, part: 'brakes', safety: 'unsafe', phone_key: expect.any(String) });
  });

  test('without a signal the report waits on the phone', async () => {
    axios.post.mockRejectedValue(new Error('Network Error'));
    serve({ '/api/truck/': mine });
    openAs('driver', '/maintenance');
    fireEvent.change(await screen.findByLabelText('What is wrong?'), { target: { value: 'brakes' } });
    fireEvent.click(screen.getByLabelText('Not safe, or it does not move'));
    clickButton('Report the problem');
    expect(await screen.findByText(/Do not drive this truck, and call your office/)).toBeInTheDocument();
    expect(within(screen.getByRole('list', { name: 'Kept on this phone' })).getByText(/Brakes/)).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem('outbox'))[0]).toMatchObject({ type: 'problem', tripId: null });
  });

  test('a driver sees how an earlier report ended, and when a truck is not safe', async () => {
    serve({ '/api/truck/': {
      ...mine, trucks: [{ ...mine.trucks[0], problems: [{ ...problem, is_unsafe: true }] }],
      ended: [{ ...problem, id: 8, truck: 'KDA 123A', closed_at: '2026-02-06T09:00:00Z', closed_by: 'Ben', repair: 'New pads' }],
    } });
    openAs('driver', '/maintenance');
    expect(await screen.findByText('Do not drive this truck.')).toBeInTheDocument();
    expect(screen.getByText('Repaired: New pads')).toBeInTheDocument();
  });

  test('the cab warns about an unsafe truck', async () => {
    serve({ '/cab/': { ...quietCab, off_road: 'brakes' } });
    openAs('driver', DRIVER_HOME);
    expect(await screen.findByText(/It was reported as not safe: brakes/)).toBeInTheDocument();
  });

  test('the office sees the trucks that need the workshop first', async () => {
    serve({ '/office/maintenance/': list });
    openAs('dispatcher', '/maintenance');
    expect(await screen.findByRole('link', { name: 'KDA 123A' })).toHaveAttribute('href', '/maintenance/5');
    expect(screen.getByText('Oil: 300 km over')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'KDB 2' })).not.toBeInTheDocument();
    clickButton('All trucks (2)');
    expect(screen.getByRole('link', { name: 'KDB 2' })).toBeInTheDocument();
    expect(screen.getByText('No service plan yet')).toBeInTheDocument();
  });

  test('a repair finishes a problem and a service together', async () => {
    axios.post.mockResolvedValue({ data: { ...full, problems: [], status: 'valid' } });
    serve({ '/maintenance/5/': full });
    openAs('owner', '/maintenance/5');
    expect(await screen.findByText('110,300 km')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'trip 2' })).toHaveAttribute('href', '/trips/2');
    clickButton('Add a repair');
    type('What was done?', 'Pads and oil');
    fireEvent.click(screen.getByLabelText('Repaired: brakes'));
    expect(screen.getByLabelText('Odometer (km), optional')).not.toBeRequired();
    fireEvent.click(screen.getByLabelText('Service done: Oil'));
    type('Odometer (km)', '110400');
    clickButton('Save the repair');
    expect(await screen.findByText('The repair was saved.')).toBeInTheDocument();
    const [url, sent] = axios.post.mock.calls[0];
    expect(url).toMatch('/office/maintenance/5/repairs/');
    expect(sent).toEqual({ work: 'Pads and oil', done_on: '2026-02-05', workshop: '', odometer: '110400', cost: null, currency: 'KES', plans: [4], problems: [7] });
    expect(screen.getByText('Nobody has reported a problem that is still open.')).toBeInTheDocument();
  });

  test('a problem can be held, and only closed with words', async () => {
    axios.post.mockResolvedValue({ data: full });
    serve({ '/maintenance/5/': full });
    openAs('owner', '/maintenance/5');
    fireEvent.click(await screen.findByRole('button', { name: 'Take it off the road' }));
    await waitFor(() => expect(axios.post.mock.calls[0]).toEqual([expect.stringMatching('/5/problems/7/'), { action: 'hold' }, expect.anything()]));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Take it off the road' })).toBeEnabled());
    clickButton('No repair needed');
    expect(screen.getByRole('button', { name: 'Close the problem' })).toBeDisabled();
    type(/What was found/, 'Only dust, Ben looked');
    clickButton('Close the problem');
    await waitFor(() => expect(axios.post.mock.calls[1][1]).toEqual({ action: 'close', outcome: 'Only dust, Ben looked' }));
    expect(await screen.findByText('The problem was closed.')).toBeInTheDocument();
  });

  test('a plan is changed, and the reasons of Django show beside the box', async () => {
    axios.put.mockRejectedValue({ response: { status: 400, data: { name: ['This truck already has a plan with this name.'] } } });
    serve({ '/maintenance/5/': full });
    openAs('owner', '/maintenance/5');
    fireEvent.click(await screen.findByRole('button', { name: 'Change Oil' }));
    expect(screen.getByLabelText('Every how many km?')).toHaveValue(10000);
    type('Every how many km?', '');
    type('Every how many months?', '6');
    clickButton('Save the plan');
    expect(await screen.findByText('This truck already has a plan with this name.')).toBeInTheDocument();
    expect(axios.put.mock.calls[0][1]).toMatchObject({ every: null, every_months: '6', start_odometer: 100000 });
  });
});

describe('cargo and documents', () => {
  const check = {
    id: 8, stop: 'pickup', lines: [{ name: 'Tea', planned: 40, counted: 38, damaged: 1 }], seal: 'A1', note: '', place: 'Voi', by: 'Asha Test', checked_at: '2026-02-05T09:00:00Z',
    sent_at: null, settled_at: null, settled_by: null, outcome: '', photos: [21], problems: ['Tea: 40 planned, but 38 loaded.'], is_old: false, is_signed: null,
  };
  const cargo = { can_add: true, next: 'drop_off', seal: 'A1', most_photos: 4, planned: [{ name: 'Tea', count: 40 }], loaded: [{ name: 'Tea', count: 38, damaged: 1 }], checks: [check] };
  const fresh = { ...cargo, next: 'pickup', seal: '', loaded: null, checks: [] };
  const permit = {
    id: 4, label: 'Road permit', kind: 'permit', kind_name: 'Permit', owner: { type: 'truck', id: 5, name: 'KDA 123A' }, is_pdf: false, size_kb: 200, office_only: false,
    expiry: { date: '2026-02-20', status: 'expires_soon' }, added_at: '2026-02-01T09:00:00Z', added_by: 'Ben', can_remove: true,
  };
  const papers = {
    documents: [permit], more: false, counts: { all: 1, soon: 1, trip: 0, truck: 1, driver: 0 }, kinds: [['permit', 'Permit'], ['insurance', 'Insurance'], ['other', 'Something else']],
    dated_elsewhere: { truck: ['insurance'], driver: [], trip: [] }, can_hide: true, biggest_pdf: 5000000, owners: { trip: [[3, 'Trip 3, 5 Feb 2026']], truck: [[5, 'KDA 123A']], driver: [] },
  };
  const trip = {
    id: 3, status: 'in_progress', pickup_location: { place: 'Nairobi' }, drop_off_location: { place: 'Voi' }, current_location: { place: 'Voi' }, pickup_time: '2026-02-05T08:00:00Z',
    drop_off_time: '2026-02-06T08:00:00Z', distance: null, estimated_duration_hours: null, fuel_stops_required: null, vehicle: null, co_driver: null, client: null, cargo: [], warnings: [],
    driver: { name: 'Asha Test', phone: '', licence_number: '', licence_country: '', licence_expiry: null },
  };
  const serve = (answers) => {
    const others = axios.get.getMockImplementation();
    axios.get.mockImplementation((url) => {
      const found = Object.entries(answers).find(([part]) => url.includes(part));
      return found ? Promise.resolve({ data: found[1] }) : url.endsWith('/trips/3/') ? Promise.resolve({ data: trip }) : others(url);
    });
  };
  const type = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const pick = (label, file) => fireEvent.change(screen.getByLabelText(label), { target: { files: [file] } });
  const photo = new File(['x'], 'cargo.jpg', { type: 'image/jpeg' });
  beforeEach(() => {
    axios.post.mockReset();
    axios.delete.mockReset();
    shrinkPhoto.mockResolvedValue('data:image/jpeg;base64,small');
    URL.createObjectURL = jest.fn(() => 'blob:file');
    URL.revokeObjectURL = jest.fn();
  });

  test('a driver counts the goods with a photo and the seal', async () => {
    axios.post.mockResolvedValue({ data: cargo });
    serve({ '/trips/3/cargo/': fresh });
    openAs('driver', '/trips/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Count at the pickup' }));
    expect(screen.getByText('40 planned')).toBeInTheDocument();
    expect(screen.getByLabelText('You count')).toHaveValue(null); // never filled in for them
    type('You count', '38');
    type('Of these, damaged', '1');
    type('Seal number (empty if there is no seal)', ' A1 ');
    pick('Add a photo', photo);
    expect(await screen.findByAltText('Your 1')).toBeInTheDocument();
    clickButton('Save the count');
    expect(await screen.findByText('Saved.')).toBeInTheDocument();
    const [url, sent] = axios.post.mock.calls[0];
    expect(url).toMatch('/trips/3/cargo/');
    expect(sent).toMatchObject({ stop: 'pickup', seal: 'A1', lines: [{ name: 'Tea', counted: 38, damaged: 1 }], photos: ['data:image/jpeg;base64,small'], phone_key: expect.any(String) });
  });

  test('without a signal the count waits on the phone', async () => {
    axios.post.mockRejectedValue(new Error('Network Error'));
    serve({ '/trips/3/cargo/': fresh });
    openAs('driver', '/trips/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Count at the pickup' }));
    type('You count', '40');
    clickButton('Save the count');
    expect(await screen.findByText(/It is kept on your phone/)).toBeInTheDocument();
    expect(within(screen.getByRole('list', { name: 'Kept on this phone' })).getByText(/40 x Tea/)).toBeInTheDocument();
  });

  test('the delivery is compared with what was loaded, and other goods can be added', async () => {
    axios.post.mockRejectedValue({ response: { status: 400, data: { lines: [{ name: ['Too long.'] }] } } });
    serve({ '/trips/3/cargo/': cargo });
    openAs('driver', '/trips/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Count at the delivery' }));
    expect(screen.getByText('38 were loaded')).toBeInTheDocument();
    type('You count', '38');
    clickButton('Add other goods');
    type('What is it?', 'Cups');
    fireEvent.change(screen.getAllByLabelText('You count')[1], { target: { value: '5' } });
    clickButton('Save the count');
    expect(await screen.findByText('Too long.')).toBeInTheDocument();
    expect(axios.post.mock.calls[0][1].lines).toEqual([{ name: 'Tea', counted: 38, damaged: 0 }, { name: 'Cups', counted: 5, damaged: 0 }]);
  });

  test('a new seal needs its number and a reason, not a count', async () => {
    axios.post.mockResolvedValue({ data: cargo });
    serve({ '/trips/3/cargo/': cargo });
    openAs('driver', '/trips/3');
    fireEvent.click(await screen.findByRole('button', { name: 'New seal on the way' }));
    expect(screen.queryByLabelText('You count')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Who opened it, and why?')).toBeRequired();
    type('Number of the new seal', 'C3');
    type('Who opened it, and why?', 'Customs');
    clickButton('Save the new seal');
    await waitFor(() => expect(axios.post.mock.calls[0][1]).toMatchObject({ stop: 'on_way', seal: 'C3', note: 'Customs' }));
    expect(axios.post.mock.calls[0][1]).not.toHaveProperty('lines');
  });

  test('the receiver sees the count before they sign', async () => {
    const steps = { now: '2026-02-05T10:00:00Z', company: 'Test', left: ['delivered'], steps: [], stops: [] };
    const counted = { ...cargo, checks: [check, { ...check, id: 9, stop: 'drop_off', problems: [] }] };
    serve({ '/trips/3/cargo/': counted, '/trips/3/steps/': steps });
    openAs('driver', '/trips/3');
    fireEvent.click(await screen.findByRole('button', { name: 'Delivered' }));
    expect((await screen.findByText('Show this to the receiver before they sign.')).parentElement).toHaveTextContent('38 x Tea (1 damaged). Seal A1.');
  });

  test('the office sees a difference, opens the photo and closes it', async () => {
    axios.post.mockResolvedValue({ data: cargo });
    serve({ '/trips/3/cargo/': cargo, '/cargo/photos/21/': 'photo' });
    openAs('dispatcher', '/trips/3');
    expect(await screen.findByText('Tea: 40 planned, but 38 loaded.')).toBeInTheDocument();

    clickButton('See the photos (1)');
    expect(await screen.findByAltText('Cargo photo 1, opens in full size')).toHaveAttribute('src', 'blob:file');
    clickButton('Write how it ended');
    type(/What happened/, 'Two came later');
    clickButton('Close this difference');
    expect(await screen.findByText('This difference is closed.')).toBeInTheDocument();
    expect(axios.post.mock.calls[0].slice(0, 2)).toEqual([expect.stringMatching('/office/trips/3/cargo/8/'), { outcome: 'Two came later' }]);
  });

  test('the office finds, adds and removes documents', async () => {
    window.confirm = jest.fn(() => true);
    axios.post.mockResolvedValue({ data: papers });
    axios.delete.mockResolvedValue({});
    serve({ '/api/documents/': papers });
    openAs('owner', '/documents');
    expect(await screen.findByRole('link', { name: 'KDA 123A' })).toHaveAttribute('href', '/maintenance/5');
    type('Find a document', 'kda');
    clickButton('Find');
    await waitFor(() => expect(axios.get.mock.calls.some(([url]) => url.includes('q=kda'))).toBe(true));
    clickButton('Remove Road permit, KDA 123A');
    expect(await screen.findByText('The document was removed.')).toBeInTheDocument();
    expect(axios.delete.mock.calls[0][0]).toMatch('/api/documents/4/');
    clickButton('Add a document');
    type('What does it belong to?', 'truck-5');
    type('What is it?', 'insurance');
    expect(screen.queryByLabelText('Runs out on (if it does)')).not.toBeInTheDocument();
    type('What is it?', 'permit');
    type('Runs out on (if it does)', '2027-01-01');
    clickButton('Save the document');
    expect(await screen.findByText('Take a photo or choose a file first.')).toBeInTheDocument();
    pick('Take a photo or choose a file', photo);
    await screen.findByAltText('Your document');
    clickButton('Save the document');
    expect(await screen.findByText('The document was saved.')).toBeInTheDocument();
    expect(axios.post.mock.calls[0][1]).toMatchObject({ owner: 'truck', owner_id: 5, kind: 'permit', expires_on: '2027-01-01', office_only: false, file: 'data:image/jpeg;base64,small' });
  });

  test('a driver opens a PDF, and one that is too big is not sent', async () => {
    const mine = { ...papers, can_hide: false, documents: [{ ...permit, is_pdf: true, can_remove: false }], biggest_pdf: 3 };
    serve({ '/documents/4/file/': 'pdf', '/api/documents/': mine });
    openAs('driver', '/documents');
    fireEvent.click(await screen.findByRole('button', { name: 'Open Road permit, KDA 123A' }));
    expect(await screen.findByRole('link', { name: 'Save the PDF' })).toHaveAttribute('download', 'Road permit, KDA 123A.pdf');
    expect(screen.queryByRole('button', { name: /Remove/ })).not.toBeInTheDocument();
    clickButton('Add a document');
    expect(screen.queryByLabelText(/Only for the office/)).not.toBeInTheDocument();
    pick('Take a photo or choose a file', new File(['12345'], 'big.pdf', { type: 'application/pdf' }));
    expect(await screen.findByText(/This PDF is too big/)).toBeInTheDocument();
  });
});
