import axios from 'axios';

// The one place that knows where Django lives. When deploying, set
// REACT_APP_API_URL before running the build.
const API_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

// Tells Django who is asking, using the token saved at login
const withToken = () => ({
  headers: { Authorization: `Token ${localStorage.getItem('token')}` },
});

// A poor signal can leave a request hanging. After this long the phone keeps it and tries again (see outbox.js).
const notForever = () => ({ ...withToken(), timeout: 20000 });

export const logIn = (credentials) => axios.post(`${API_URL}/api/Login/`, credentials);
export const signUp = (details) => axios.post(`${API_URL}/api/SignupForm/`, details);
export const sendMessage = (details) => axios.post(`${API_URL}/api/contact/`, details);
export const forgotPassword = (details) => axios.post(`${API_URL}/api/password/forgot/`, details);
export const resetPassword = (details) => axios.post(`${API_URL}/api/password/reset/`, details);
export const changePassword = (details) => axios.post(`${API_URL}/api/password/change/`, details, withToken());
export const startDemo = (choice) => axios.post(`${API_URL}/api/demo/`, choice);
export const switchDemo = (role) => axios.post(`${API_URL}/api/demo/role/`, { role }, withToken());
export const getPlan = () => axios.get(`${API_URL}/api/plan/`, withToken());
export const getEmail = () => axios.get(`${API_URL}/api/email/`, withToken());
export const changeEmail = (details) => axios.put(`${API_URL}/api/email/`, details, withToken());
export const sendConfirmation = () => axios.post(`${API_URL}/api/email/send/`, {}, withToken());
export const confirmEmail = (token) => axios.post(`${API_URL}/api/email/confirm/`, { token });
export const getNotifications = () => axios.get(`${API_URL}/api/notifications/`, withToken());
export const readNotifications = (ids) => axios.post(`${API_URL}/api/notifications/`, { ids }, withToken());
export const getProfile = () => axios.get(`${API_URL}/api/profile/`, withToken());
export const saveProfile = (details) => axios.put(`${API_URL}/api/profile/`, details, withToken());
export const getTrips = () => axios.get(`${API_URL}/api/trips/`, withToken());
export const getTrip = (id) => axios.get(`${API_URL}/api/trips/${encodeURIComponent(id)}/`, withToken());
export const getDuty = (id) => axios.get(`${API_URL}/api/trips/${encodeURIComponent(id)}/duty/`, withToken());
export const changeDuty = (id, change) => axios.post(`${API_URL}/api/trips/${encodeURIComponent(id)}/duty/`, change, notForever());
export const getSteps = (id) => axios.get(`${API_URL}/api/trips/${encodeURIComponent(id)}/steps/`, withToken());
export const saveStep = (id, step) => axios.post(`${API_URL}/api/trips/${encodeURIComponent(id)}/steps/`, step, notForever());
const trip = (id, path) => `${API_URL}/api/trips/${encodeURIComponent(id)}/${path}`;
export const getRoute = (id) => axios.get(trip(id, 'route/'), withToken());
export const getStops = (id) => axios.get(trip(id, 'stops/'), withToken());
export const getRest = (id) => axios.get(trip(id, 'rest/'), withToken());
export const saveRest = (id, choice) => axios.post(trip(id, 'rest/'), choice, notForever());
export const getOffers = () => axios.get(`${API_URL}/api/offers/`, withToken());
export const getTripOffer = (id) => axios.get(trip(id, 'offer/'), withToken());
export const answerOffer = (id, answer) => axios.post(trip(id, 'offer/'), answer, notForever());
export const askDriver = (id, who = {}) => axios.post(`${API_URL}/api/office/trips/${encodeURIComponent(id)}/ask/`, who, withToken());
export const getSos = () => axios.get(`${API_URL}/api/sos/`, withToken());
export const sendSos = (_, alert) => axios.post(`${API_URL}/api/sos/`, alert, { ...withToken(), timeout: 10000 });
export const changeSos = (id, details) => axios.post(`${API_URL}/api/sos/${id}/`, details, notForever());
export const getOfficeSos = () => axios.get(`${API_URL}/api/office/sos/`, withToken());
export const answerSos = (id, answer) => axios.post(`${API_URL}/api/office/sos/${id}/`, answer, notForever());
export const saveSosPhone = (phone) => axios.post(`${API_URL}/api/office/sos/phone/`, { phone }, withToken());
export const getReturns = () => axios.get(`${API_URL}/api/office/returns/`, withToken());
export const getSites = () => axios.get(`${API_URL}/api/office/sites/`, withToken());
export const getSlots = () => axios.get(office('slots/'), withToken());
export const getTripSlots = (id) => axios.get(trip(id, 'slots/'), withToken());
export const bookSlot = (id, slot) => axios.post(trip(id, 'slots/'), slot, withToken());
export const endSlot = (id, stop) => axios.delete(trip(id, 'slots/'), { ...withToken(), data: { stop } });
export const getTripSites = (id) => axios.get(trip(id, 'sites/'), withToken());
export const rateStop = (id, rating) => axios.post(trip(id, 'sites/'), rating, notForever());
export const getMapSettings = () => axios.get(`${API_URL}/api/map/`, withToken());
export const getStopsInView = (view) => axios.get(`${API_URL}/api/map/stops/?${new URLSearchParams(view)}`, withToken());
export const findMapTowns = (typed) => axios.get(`${API_URL}/api/map/towns/?q=${encodeURIComponent(typed)}`, withToken());
export const trafficUrl = `${API_URL}/api/map/traffic/{z}/{x}/{y}.png`;
export const trafficHeaders = () => withToken().headers;
export const getRoutes = () => axios.get(`${API_URL}/api/office/routes/`, withToken());
// ends is { start, end }, with start_site or end_site instead for an exact place
export const getRoadBetween = (ends) => axios.get(`${API_URL}/api/office/road/?${new URLSearchParams(ends)}`, withToken());
export const getExpenses = (id) => axios.get(trip(id, 'expenses/'), withToken());
export const addExpense = (id, expense) => axios.post(trip(id, 'expenses/'), expense, notForever());
export const removeExpense = (id, expenseId) => axios.delete(trip(id, `expenses/${expenseId}/`), withToken());
// Borders: papers, route and times
const officeBorder = (id, path) => `${API_URL}/api/office/trips/${encodeURIComponent(id)}/border/${path}/`;
export const getBorder = (id) => axios.get(trip(id, 'border/'), withToken());
export const saveBorderMoment = (id, moment) => axios.post(trip(id, 'border/'), moment, notForever());
export const saveBorderRoute = (id, countries) => axios.put(officeBorder(id, 'route'), { countries }, withToken());
export const saveBorderPaper = (id, paper) => axios.post(officeBorder(id, 'papers'), paper, withToken());
export const lookUpBorders = (question) => axios.get(`${API_URL}/api/office/borders/?${new URLSearchParams(question)}`, withToken());

export const getFuel = (id) => axios.get(`${API_URL}/api/trips/${encodeURIComponent(id)}/fuel/`, withToken());
export const addFuel = (id, fillUp) => axios.post(`${API_URL}/api/trips/${encodeURIComponent(id)}/fuel/`, fillUp, { ...withToken(), timeout: fillUp.receipt ? 90000 : 20000 }); // a photo takes longer on a slow signal
const fuelPage = (path) => `${API_URL}/api/fuel/${path}`;
export const getStationHere = ({ lat, lng }) => axios.get(fuelPage(`here/?${new URLSearchParams({ lat, lng })}`), withToken());
export const addReceipt = (id, receipt) => axios.post(fuelPage(`${id}/receipt/`), { receipt }, { ...withToken(), timeout: 90000 });
export const getReceipt = (id) => axios.get(fuelPage(`receipts/${id}/`), { ...withToken(), responseType: 'blob' });
export const getFuelChecks = (show, page) => axios.get(`${API_URL}/api/office/fuel/?show=${show}&page=${page}`, withToken());
export const markFuelChecked = (id, note) => axios.post(`${API_URL}/api/office/fuel/${id}/`, { note }, withToken());

export const getCountries = () => axios.get(`${API_URL}/api/countries/`);
export const checkInvite = (invite) => axios.post(`${API_URL}/api/invite/`, { invite });

// For owners
export const getTeam = () => axios.get(`${API_URL}/api/team/`, withToken());
export const setAccess = (id, isActive) => axios.patch(`${API_URL}/api/team/${id}/`, { is_active: isActive }, withToken());
export const getTripMoney = (id) => axios.get(trip(id, 'money/'), withToken());
export const getComparison = (id) => axios.get(trip(id, 'estimate/'), withToken());
export const setPrice = (id, price) => axios.patch(trip(id, 'money/'), price, withToken());
export const makeInvoice = (id, details) => axios.post(trip(id, 'invoice/'), details, withToken());
const share = (id) => `${API_URL}/api/office/trips/${encodeURIComponent(id)}/share/`;
const requests = (path = '') => `${API_URL}/api/office/requests/${path}`;
export const getShareLink = (id) => axios.get(share(id), withToken());
export const switchShareLink = (id, isOn) => (isOn ? axios.post(share(id), {}, withToken()) : axios.delete(share(id), withToken()));
export const getRequestLink = () => axios.get(requests('link/'), withToken());
export const switchRequestLink = (isOn) => (isOn ? axios.post(requests('link/'), {}, withToken()) : axios.delete(requests('link/'), withToken()));
export const getLoadRequests = (show, page) => axios.get(requests(`?show=${show}&page=${page}`), withToken());
const regular = (path = '') => office(`regular/${path}`);
export const getRegularTrips = () => axios.get(regular(), withToken());
export const getRegularTrip = (id) => axios.get(regular(`${encodeURIComponent(id)}/`), withToken());
export const getRegularFrom = (tripId) => axios.get(regular(`from/${encodeURIComponent(tripId)}/`), withToken());
export const saveRegularTrip = (id, details) => (id ? axios.patch(regular(`${id}/`), details, withToken()) : axios.post(regular(), details, withToken()));
const regularDay = (id, day) => regular(`${encodeURIComponent(id)}/days/${encodeURIComponent(day)}/`);
export const getRegularDay = (id, day) => axios.get(regularDay(id, day), withToken());
export const planRegularDay = (id, day, trip) => axios.post(regularDay(id, day), trip, withToken());
export const skipRegularDay = (id, day) => axios.post(regularDay(id, day), { skip: true }, withToken());
export const restoreRegularDay = (id, day) => axios.delete(regularDay(id, day), withToken());
export const getLoadRequest = (id) => axios.get(requests(`${encodeURIComponent(id)}/`), withToken());
export const acceptRequest = (id, trip) => axios.post(requests(`${encodeURIComponent(id)}/accept/`), trip, withToken());
export const getEstimate = (id, currency) => axios.get(requests(`${encodeURIComponent(id)}/estimate/${currency ? `?currency=${currency}` : ''}`), withToken());
export const savePrice = (id, figures) => axios.put(requests(`${encodeURIComponent(id)}/estimate/`), figures, withToken());
export const removePrice = (id) => axios.delete(requests(`${encodeURIComponent(id)}/estimate/`), withToken());
const usualCosts = `${API_URL}/api/office/usual-costs/`;
export const saveUsualCosts = (figures) => axios.put(usualCosts, figures, withToken());
export const forgetUsualCosts = () => axios.delete(usualCosts, withToken());
export const declineRequest = (id) => axios.post(requests(`${encodeURIComponent(id)}/decline/`), {}, withToken());
// For clients without an account, so without a token. The code from the link goes in the body.
export const followTrip = (code) => axios.post(`${API_URL}/api/follow/`, { code });
export const openBill = (code) => axios.post(`${API_URL}/api/bill/`, { code });
export const openStatement = (code) => axios.post(`${API_URL}/api/statement/`, { code });
export const answerBill = (answer) => axios.post(`${API_URL}/api/bill/answer/`, answer);
export const checkAskLink = (code) => axios.post(`${API_URL}/api/ask/`, { code });
export const askForTruck = (request) => axios.post(`${API_URL}/api/ask/`, request);
export const findAskTowns = (code, q) => axios.post(`${API_URL}/api/ask/towns/`, { code, q });
export const getAgent = () => axios.get(`${API_URL}/api/agent/`, withToken());
export const getAgentToday = () => axios.get(`${API_URL}/api/agent/today/`, withToken()); // with the answers of ask.py
export const getAgentHistory = (page) => axios.get(`${API_URL}/api/agent/?show=history&page=${page}`, withToken());
export const decideSuggestion = (id, decision) => axios.post(`${API_URL}/api/agent/${encodeURIComponent(id)}/`, decision, withToken());
export const getMoney = (days) => axios.get(`${API_URL}/api/money/?days=${days}`, withToken());
export const getInvoices = (show, page) => axios.get(`${API_URL}/api/invoices/?show=${show}&page=${page}`, withToken());
export const getInvoice = (id) => axios.get(`${API_URL}/api/invoices/${encodeURIComponent(id)}/`, withToken());
export const changeInvoice = (id, action, details) => axios.patch(`${API_URL}/api/invoices/${encodeURIComponent(id)}/`, { action, ...details }, withToken());
const invoice = (id, path) => `${API_URL}/api/invoices/${encodeURIComponent(id)}/${path}/`;
export const getInvoiceLink = (id) => axios.get(invoice(id, 'link'), withToken());
export const switchInvoiceLink = (id, isOn) => (isOn ? axios.post(invoice(id, 'link'), {}, withToken()) : axios.delete(invoice(id, 'link'), withToken()));
export const getWorldWarehouses = (view) => axios.get(`${API_URL}/api/warehouses/world/?${new URLSearchParams(view)}`, withToken());
// near is { lat, lng } to get the nearest first, or nothing
export const findWarehouses = (q, near) => axios.get(`${API_URL}/api/warehouses/find/?${new URLSearchParams({ q, ...(near && { lat: near.lat, lng: near.lng }) })}`, withToken());
export const searchOffice = (q) => axios.get(office(`search/?${new URLSearchParams({ q })}`), withToken());
export const getWarehouses = () => axios.get(`${API_URL}/api/warehouses/`, withToken());
export const saveWarehouse = (id, details) => (id ? axios.patch(`${API_URL}/api/warehouses/${id}/`, details, withToken()) : axios.post(`${API_URL}/api/warehouses/`, details, withToken()));
export const removeWarehouse = (id) => axios.delete(`${API_URL}/api/warehouses/${id}/`, withToken());
export const addWarehousePhoto = (id, photo) => axios.post(`${API_URL}/api/warehouses/${id}/photos/`, { photo }, withToken());
export const getWarehousePhoto = (id) => axios.get(`${API_URL}/api/warehouses/photos/${id}/`, { ...withToken(), responseType: 'blob' });
export const removeWarehousePhoto = (id) => axios.delete(`${API_URL}/api/warehouses/photos/${id}/`, withToken());
export const getStatements = (month) => axios.get(`${API_URL}/api/statements/${month ? `?month=${encodeURIComponent(month)}` : ''}`, withToken());
const statement = (client, month) => `${API_URL}/api/statements/${encodeURIComponent(client)}/${encodeURIComponent(month)}/`;
export const getStatement = (client, month) => axios.get(statement(client, month), withToken());
export const switchStatementLink = (client, month, isOn) => (isOn ? axios.post(statement(client, month), {}, withToken()) : axios.delete(statement(client, month), withToken()));
export const replyToClient = (id, answer, reply) => axios.post(invoice(id, 'reply'), { answer, reply }, withToken());
export const inviteToTeam = (invite) => axios.post(`${API_URL}/api/team/invites/`, invite, withToken());
export const cancelInvite = (id) => axios.delete(`${API_URL}/api/team/invites/${id}/`, withToken());

// For owners and dispatchers. kind is vehicles, clients, drivers or trips.
const office = (path) => `${API_URL}/api/office/${path}`;
export const getCab = () => axios.get(`${API_URL}/api/cab/`, withToken());
export const getOverview = () => axios.get(office('overview/'), withToken());
export const getRecords = (kind) => axios.get(office(`${kind}/`), withToken());
export const addRecord = (kind, details) => axios.post(office(`${kind}/`), details, withToken());
export const saveRecord = (kind, id, details) => axios.patch(office(`${kind}/${encodeURIComponent(id)}/`), details, withToken());
export const checkVehicle = (id) => axios.post(office(`vehicles/${id}/check/`), {}, withToken());
export const getOfficeTrips = (show, page) => axios.get(office(`trips/?show=${show}&page=${page}`), withToken());
export const getOfficeTrip = (id) => axios.get(office(`trips/${encodeURIComponent(id)}/`), withToken());
export const findMatches = (load) => axios.get(office(`match/?${new URLSearchParams(load)}`), withToken());
const care = (path = '') => office(`maintenance/${path}`);
export const getMyTruck = () => axios.get(`${API_URL}/api/truck/`, withToken());
export const reportProblem = (_, problem) => axios.post(`${API_URL}/api/truck/`, problem, notForever());
export const getMaintenance = () => axios.get(care(), withToken());
export const getTruckCare = (id) => axios.get(care(`${encodeURIComponent(id)}/`), withToken());
export const saveServicePlan = (id, planId, plan) => (planId ? axios.put(care(`${id}/plans/${planId}/`), plan, withToken()) : axios.post(care(`${id}/plans/`), plan, withToken()));
export const deletePlan = (id, planId) => axios.delete(care(`${id}/plans/${planId}/`), withToken());
export const addRepair = (id, repair) => axios.post(care(`${id}/repairs/`), repair, withToken());
export const removeRepair = (id, repairId) => axios.delete(care(`${id}/repairs/${repairId}/`), withToken());
export const changeTruckProblem = (id, problemId, details) => axios.post(care(`${id}/problems/${problemId}/`), details, withToken());
export const getCargo = (id) => axios.get(trip(id, 'cargo/'), withToken());
export const checkCargo = (id, check) => axios.post(trip(id, 'cargo/'), check, { ...withToken(), timeout: check.photos?.length ? 120000 : 20000 });
export const getCargoPhoto = (id) => axios.get(`${API_URL}/api/cargo/photos/${id}/`, { ...withToken(), responseType: 'blob' });
export const settleCargo = (id, checkId, outcome) => axios.post(office(`trips/${encodeURIComponent(id)}/cargo/${checkId}/`), { outcome }, withToken());
const papers = (path = '') => `${API_URL}/api/documents/${path}`;
export const getDocuments = (question) => axios.get(papers(`?${new URLSearchParams(question)}`), withToken());
export const addDocument = (_, document) => axios.post(papers(), document, { ...withToken(), timeout: 120000 });
export const getDocumentFile = (id) => axios.get(papers(`${id}/file/`), { ...withToken(), responseType: 'blob' });
export const removeDocument = (id) => axios.delete(papers(`${id}/`), withToken());
export const getUnits = () => axios.get(office('units/'), withToken());
export const findTowns = (typed) => axios.get(office(`towns/?q=${encodeURIComponent(typed)}`), withToken());
