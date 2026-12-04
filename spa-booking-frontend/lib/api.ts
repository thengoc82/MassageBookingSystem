const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:5000/api';

async function handleResponse(r: Response) {
  const data = await r.json();
  if (!r.ok) {
    const errBody = data.error || {};
    const msg = typeof errBody === 'string' ? errBody : errBody.message || 'Request failed';
    const err: any = new Error(msg);
    err.status = r.status;
    err.code = errBody.code || errBody.message || msg;
    err.data = data;
    err.details = errBody.details;
    throw err;
  }
  return data;
}

function authHeaders(): Record<string, string> {
  const token = typeof window !== 'undefined' ? localStorage.getItem('access_token') : null;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

const CUSTOMER_ACCESS_KEY = 'customer_booking_access';

export function saveCustomerBookingAccess(phone: string, token: string) {
  sessionStorage.setItem(CUSTOMER_ACCESS_KEY, JSON.stringify({ phone, token }));
}

export function clearCustomerBookingAccess() {
  if (typeof window !== 'undefined') sessionStorage.removeItem(CUSTOMER_ACCESS_KEY);
}

export function isExpiredJwt(token: string): boolean {
  try {
    const payload = token.split('.')[1];
    if (!payload) return false;
    const base64 = payload.replace(/-/g, '+').replace(/_/g, '/');
    const claims = JSON.parse(atob(base64.padEnd(Math.ceil(base64.length / 4) * 4, '=')));
    return typeof claims.exp === 'number' && claims.exp * 1000 <= Date.now();
  } catch {
    // An opaque or malformed token still gets checked by the API.
    return false;
  }
}

export function getCustomerBookingAccess(): { phone: string; token: string } | null {
  if (typeof window === 'undefined') return null;
  try {
    const value = JSON.parse(sessionStorage.getItem(CUSTOMER_ACCESS_KEY) || 'null');
    if (typeof value?.phone !== 'string' || typeof value?.token !== 'string') return null;
    if (isExpiredJwt(value.token)) {
      clearCustomerBookingAccess();
      return null;
    }
    return value;
  } catch {
    return null;
  }
}

function customerBookingHeaders(): Record<string, string> {
  const customer = getCustomerBookingAccess();
  return customer ? { Authorization: `Bearer ${customer.token}` } : {};
}

function bookingHeaders(): Record<string, string> {
  const staff = authHeaders();
  return staff.Authorization ? staff : customerBookingHeaders();
}

async function authFetch(url: string, options: RequestInit = {}) {
  const headers = {
    'Content-Type': 'application/json',
    ...authHeaders(),
    ...(options.headers || {}),
  };
  const response = await fetch(url, { ...options, headers });
  return handleResponse(response);
}

export async function login(data: any) {
  const response = await fetch(`${API_BASE_URL}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  });
  const result = await handleResponse(response);
  return result;
}

const PAYMENT_TOKEN_PREFIX = 'payment-token-';

export function savePaymentToken(bookingId: number, token: string): void {
  if (typeof window === 'undefined' || !token) return;
  try {
    sessionStorage.setItem(`${PAYMENT_TOKEN_PREFIX}${bookingId}`, token);
  } catch { /* Ignore storage restrictions. */ }
}

export function getPaymentToken(bookingId: number): string | null {
  if (typeof window === 'undefined') return null;
  try {
    return sessionStorage.getItem(`${PAYMENT_TOKEN_PREFIX}${bookingId}`);
  } catch {
    return null;
  }
}

function paymentHeaders(bookingId: number): Record<string, string> {
  const paymentToken = getPaymentToken(bookingId);
  if (paymentToken) {
    return { 'X-Payment-Token': paymentToken };
  }
  return bookingHeaders();
}

export const api = {
  shops: {
    getAll: () => fetch(`${API_BASE_URL}/shops`).then(handleResponse),
    getById: (id: number) => fetch(`${API_BASE_URL}/shops/${id}`).then(handleResponse),
    getCourses: (shopId: number, type?: string) => {
      const params = type ? `?type=${type}` : '';
      return fetch(`${API_BASE_URL}/shops/${shopId}/courses${params}`).then(handleResponse);
    },
    getAvailableSlots: (shopId: number, params: any) => {
      const queryString = new URLSearchParams(params).toString();
      return fetch(`${API_BASE_URL}/shops/${shopId}/available-slots?${queryString}`).then(handleResponse);
    },
    getTherapists: (shopId: number) => fetch(`${API_BASE_URL}/shops/${shopId}/therapists`).then(handleResponse),
    suggestSlots: (shopId: number, params: Record<string, string>) => {
      const queryString = new URLSearchParams(params).toString();
      return fetch(`${API_BASE_URL}/shops/${shopId}/suggest-slots?${queryString}`).then(handleResponse);
    },
    getBedAvailability: (shopId: number, params: { date: string; startTime: string; duration: string }) => {
      const queryString = new URLSearchParams(params).toString();
      return fetch(`${API_BASE_URL}/shops/${shopId}/bed-availability?${queryString}`).then(handleResponse);
    },
    getAvailableTherapists: (shopId: number, params: any) => {
      const queryString = new URLSearchParams(params).toString();
      return fetch(`${API_BASE_URL}/shops/${shopId}/available-therapists?${queryString}`).then(handleResponse);
    }
  },

  therapists: {
    getProfile: (id: number) => fetch(`${API_BASE_URL}/therapists/${id}`).then(handleResponse),
  },

  bookings: {
    requestAccessCode: (phoneNumber: string) => fetch(`${API_BASE_URL}/booking-access/challenges`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ phoneNumber })
    }).then(handleResponse),
    verifyAccessCode: (phoneNumber: string, code: string) => fetch(`${API_BASE_URL}/booking-access/verifications`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ phoneNumber, code })
    }).then(handleResponse),
    quote: (data: any) => fetch(`${API_BASE_URL}/bookings/quote`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...bookingHeaders() },
      body: JSON.stringify(data)
    }).then(handleResponse),
    create: (data: any) => fetch(`${API_BASE_URL}/bookings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...bookingHeaders() },
      body: JSON.stringify(data)
    }).then(handleResponse),

    getAll: (params?: any) => {
      const queryString = params ? new URLSearchParams(params).toString() : '';
      return fetch(`${API_BASE_URL}/bookings?${queryString}`, { headers: customerBookingHeaders() }).then(handleResponse);
    },

    getById: (id: number, customer = false) => fetch(`${API_BASE_URL}/bookings/${id}`, {
      headers: customer ? customerBookingHeaders() : bookingHeaders()
    }).then(handleResponse),

    update: (id: number, data: any, customer = false) => fetch(`${API_BASE_URL}/bookings/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...(customer ? customerBookingHeaders() : bookingHeaders()) },
      body: JSON.stringify(data)
    }).then(handleResponse),

    cancel: (id: number) => fetch(`${API_BASE_URL}/bookings/${id}/cancel`, {
      method: 'PATCH', headers: customerBookingHeaders()
    }).then(handleResponse),

    getPayment: (id: number) => fetch(`${API_BASE_URL}/bookings/${id}/payment`, {
      headers: paymentHeaders(id),
    }).then(handleResponse),

    createPaymentAttempt: (id: number, idempotencyKey?: string) => fetch(`${API_BASE_URL}/bookings/${id}/payment/attempts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...paymentHeaders(id) },
      body: JSON.stringify(idempotencyKey ? { idempotencyKey } : {}),
    }).then(handleResponse),

    simulatePayment: (id: number, data: { outcome: 'success' | 'failure'; amount?: number; transactionRef?: string; idempotencyKey?: string; failureReason?: string }) =>
      fetch(`${API_BASE_URL}/bookings/${id}/payment/simulate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...paymentHeaders(id) },
        body: JSON.stringify(data),
      }).then(handleResponse),

    getBill: (id: number, customer = false) => fetch(`${API_BASE_URL}/bookings/${id}/bill`, {
      headers: customer ? customerBookingHeaders() : bookingHeaders()
    }).then(handleResponse),

    getPaymentQuote: (id: number, points: number, customer = false) => fetch(`${API_BASE_URL}/bookings/${id}/payment-quote?points=${points}`, {
      headers: customer ? customerBookingHeaders() : bookingHeaders()
    }).then(handleResponse),

    createPayment: (id: number, data: { method: string; pointsToUse?: number; confirm?: boolean; idempotencyKey?: string }, customer = false) => fetch(`${API_BASE_URL}/bookings/${id}/payments`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(customer ? customerBookingHeaders() : bookingHeaders()) },
      body: JSON.stringify(data)
    }).then(handleResponse),

    checkEligibility: (phoneNumber: string) => fetch(`${API_BASE_URL}/booking-eligibility-checks`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ phoneNumber })
    }).then(handleResponse)
  },

  loyalty: {
    get: (phone: string) => fetch(`${API_BASE_URL}/loyalty?phone=${encodeURIComponent(phone)}`, {
      headers: customerBookingHeaders()
    }).then(handleResponse),
  },

  profile: {
    get: (phone: string) => fetch(`${API_BASE_URL}/profile?phone=${encodeURIComponent(phone)}`, {
      headers: customerBookingHeaders()
    }).then(handleResponse),
    link: (phoneNumber: string, code: string) => fetch(`${API_BASE_URL}/profile/links`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', ...customerBookingHeaders() },
      body: JSON.stringify({ phoneNumber, code })
    }).then(handleResponse),
  },

  packages: {
    plans: () => fetch(`${API_BASE_URL}/packages/plans`).then(handleResponse),
    list: (phone: string) => fetch(`${API_BASE_URL}/packages?phone=${encodeURIComponent(phone)}`, {
      headers: customerBookingHeaders()
    }).then(handleResponse),
    get: (id: number) => fetch(`${API_BASE_URL}/packages/${id}`, { headers: customerBookingHeaders() }).then(handleResponse),
    create: (data: Record<string, unknown>) => fetch(`${API_BASE_URL}/packages`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', ...customerBookingHeaders() }, body: JSON.stringify(data)
    }).then(handleResponse),
    action: (id: number, action: 'hold' | 'cancel' | 'transfer' | 'tickets' | 'sync' | 'makeup', data: Record<string, unknown> = {}) =>
      fetch(`${API_BASE_URL}/packages/${id}/${action}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', ...customerBookingHeaders() }, body: JSON.stringify(data)
      }).then(handleResponse),
    previewWeekly: (
      planId: number,
      params: { startDate: string; shopId?: number; courseId?: number; slotTime?: string; weekday?: number; phone?: string }
    ) => {
      const qs = new URLSearchParams({ startDate: params.startDate });
      if (params.shopId) qs.set('shopId', String(params.shopId));
      if (params.courseId) qs.set('courseId', String(params.courseId));
      if (params.slotTime) qs.set('slotTime', params.slotTime);
      if (params.weekday !== undefined) qs.set('weekday', String(params.weekday));
      if (params.phone) qs.set('phone', params.phone);
      return fetch(`${API_BASE_URL}/packages/plans/${planId}/preview?${qs.toString()}`).then(handleResponse);
    },
    getPayment: (id: number) => fetch(`${API_BASE_URL}/packages/${id}/payment`, {
      headers: customerBookingHeaders()
    }).then(handleResponse),
    createPaymentAttempt: (id: number, idempotencyKey?: string) => fetch(`${API_BASE_URL}/packages/${id}/payment/attempts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...customerBookingHeaders() },
      body: JSON.stringify(idempotencyKey ? { idempotencyKey } : {}),
    }).then(handleResponse),
    simulatePayment: (
      id: number,
      data: { outcome: 'success' | 'failure'; amount?: number; transactionRef?: string; idempotencyKey?: string; failureReason?: string }
    ) =>
      fetch(`${API_BASE_URL}/packages/${id}/payment/simulate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...customerBookingHeaders() },
        body: JSON.stringify(data),
      }).then(handleResponse),
  },

  auth: {
    login: (username: string, password: string) => fetch(`${API_BASE_URL}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password })
    }).then(handleResponse)
  },

  admin: {
    getAvailableSlots: (shopId: number, params: Record<string, string>) => {
      const queryString = new URLSearchParams(params).toString();
      return authFetch(`${API_BASE_URL}/admin/shops/${shopId}/available-slots?${queryString}`);
    },
    getBookings: (params?: any) => {
      const queryString = params ? new URLSearchParams(params).toString() : '';
      return authFetch(`${API_BASE_URL}/admin/bookings?${queryString}`);
    },
    cancelBooking: (id: number) => authFetch(`${API_BASE_URL}/admin/bookings/${id}/cancel`, { method: 'PATCH' }),
    checkinBooking: (id: number) => authFetch(`${API_BASE_URL}/admin/bookings/${id}/checkin`, { method: 'PATCH' }),
    startServiceBooking: (id: number) => authFetch(`${API_BASE_URL}/admin/bookings/${id}/start-service`, { method: 'PATCH' }),
    checkoutBooking: (id: number) => authFetch(`${API_BASE_URL}/admin/bookings/${id}/checkout`, { method: 'PATCH' }),
    noShowBooking: (id: number) => authFetch(`${API_BASE_URL}/admin/bookings/${id}/no-show`, { method: 'PATCH' }),
    getPaymentAnalytics: (shopId?: number) => authFetch(`${API_BASE_URL}/admin/payments/analytics${shopId ? `?shopId=${shopId}` : ''}`),
    confirmPayment: (id: number) => authFetch(`${API_BASE_URL}/admin/payments/${id}/confirm`, { method: 'PATCH' }),
    collectCashPayment: (bookingId: number, idempotencyKey?: string) => authFetch(`${API_BASE_URL}/admin/bookings/${bookingId}/collect-cash`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(idempotencyKey ? { idempotencyKey } : {}),
    }),
    suggestStaffTransfers: (shopId: number, params: Record<string, string>) =>
      authFetch(`${API_BASE_URL}/admin/shops/${shopId}/staff-transfer-suggestions?${new URLSearchParams(params).toString()}`),
    getStaffTransfers: (status?: string) => authFetch(`${API_BASE_URL}/admin/staff-transfers${status ? `?status=${status}` : ''}`),
    requestStaffTransfer: (data: Record<string, unknown>) => authFetch(`${API_BASE_URL}/admin/staff-transfers`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
    decideStaffTransfer: (id: number, action: 'approve' | 'reject' | 'cancel') =>
      authFetch(`${API_BASE_URL}/admin/staff-transfers/${id}/${action}`, { method: 'PATCH' }),
    getPackages: (status?: string) => authFetch(`${API_BASE_URL}/admin/packages${status ? `?status=${status}` : ''}`),
    getPackage: (id: number) => authFetch(`${API_BASE_URL}/admin/packages/${id}`),
    updatePackage: (id: number, data: Record<string, unknown>) => authFetch(`${API_BASE_URL}/admin/packages/${id}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
    getPackagePlans: () => authFetch(`${API_BASE_URL}/admin/package-plans`),
    savePackagePlan: (data: Record<string, unknown>, id?: number) => authFetch(`${API_BASE_URL}/admin/package-plans${id ? `/${id}` : ''}`, {
      method: id ? 'PATCH' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }),
    getPackagePlanPurchases: (id: number) => authFetch(`${API_BASE_URL}/admin/package-plans/${id}/purchases`),
    createPackage: (data: Record<string, unknown>) => authFetch(`${API_BASE_URL}/packages`, { method: 'POST', body: JSON.stringify(data) }),
    getProfile: (phone: string) => authFetch(`${API_BASE_URL}/admin/profile?phone=${encodeURIComponent(phone)}`),
    unlinkPhone: (phoneNumber: string) => authFetch(`${API_BASE_URL}/admin/profile/links`, {
      method: 'DELETE', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ phoneNumber }),
    }),
    confirmPackage: (id: number) => authFetch(`${API_BASE_URL}/admin/packages/${id}/confirm`, { method: 'PATCH' }),

    getShops: (params?: any) => {
      const queryString = params ? new URLSearchParams(params).toString() : '';
      return authFetch(`${API_BASE_URL}/admin/shops?${queryString}`);
    },
    getShop: (id: number) => authFetch(`${API_BASE_URL}/admin/shops/${id}`),
    createShop: (data: any) => authFetch(`${API_BASE_URL}/admin/shops`, { method: 'POST', body: JSON.stringify(data) }),
    updateShop: (id: number, data: any) => authFetch(`${API_BASE_URL}/admin/shops/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),

    getTherapists: (shopId: number, params?: any) => {
      const queryString = params ? new URLSearchParams(params).toString() : '';
      return authFetch(`${API_BASE_URL}/admin/shops/${shopId}/therapists?${queryString}`);
    },
    updateTherapist: (therapistId: number, data: any) => authFetch(`${API_BASE_URL}/admin/therapists/${therapistId}`, { method: 'PATCH', body: JSON.stringify(data) }),

    getBeds: (shopId: number) => authFetch(`${API_BASE_URL}/admin/shops/${shopId}/beds`),
    createBed: (shopId: number, data: { name: string }) => authFetch(`${API_BASE_URL}/admin/shops/${shopId}/beds`, { method: 'POST', body: JSON.stringify(data) }),
    updateBed: (bedId: number, data: { name?: string; status?: string }) => authFetch(`${API_BASE_URL}/admin/beds/${bedId}`, { method: 'PATCH', body: JSON.stringify(data) }),
    deleteBed: (bedId: number) => authFetch(`${API_BASE_URL}/admin/beds/${bedId}`, { method: 'DELETE' }),

    createTherapist: (shopId: number, data: any) => authFetch(`${API_BASE_URL}/admin/shops/${shopId}/therapists`, { method: 'POST', body: JSON.stringify(data) }),
    updateTherapistQualifications: (shopId: number, therapistId: number, data: { courseIds: number[]; experienceYears?: number | null; specialties?: string | null }) =>
      authFetch(`${API_BASE_URL}/admin/shops/${shopId}/therapists/${therapistId}/qualifications`, { method: 'PUT', body: JSON.stringify(data) }),
    getTherapistSchedule: (therapistId: number, dateFrom: string, dateTo: string) =>
      authFetch(`${API_BASE_URL}/admin/therapists/${therapistId}/schedule?dateFrom=${dateFrom}&dateTo=${dateTo}`),
    getTherapistShifts: (shopId: number, params?: { therapistId?: number; dayOfWeek?: string }) => {
      const queryString = params ? new URLSearchParams(
        Object.entries(params).map(([key, value]) => [key, String(value)])
      ).toString() : '';
      return authFetch(`${API_BASE_URL}/admin/shops/${shopId}/therapist-shifts${queryString ? `?${queryString}` : ''}`);
    },
    getTherapistShift: (shiftId: number) => authFetch(`${API_BASE_URL}/admin/therapist-shifts/${shiftId}`),
    createTherapistShift: (data: { therapistId: number; dayOfWeek: string; startTime: string; endTime: string; effectiveFrom: string }) =>
      authFetch(`${API_BASE_URL}/admin/therapist-shifts`, { method: 'POST', body: JSON.stringify(data) }),
    updateTherapistShift: (shiftId: number, data: { dayOfWeek?: string; startTime?: string; endTime?: string; effectiveFrom?: string }) =>
      authFetch(`${API_BASE_URL}/admin/therapist-shifts/${shiftId}`, { method: 'PATCH', body: JSON.stringify(data) }),
    deleteTherapistShift: (shiftId: number) =>
      authFetch(`${API_BASE_URL}/admin/therapist-shifts/${shiftId}`, { method: 'DELETE' }),

    getCourses: (shopId: number, params?: any) => {
      const queryString = params ? new URLSearchParams(params).toString() : '';
      return authFetch(`${API_BASE_URL}/admin/shops/${shopId}/courses?${queryString}`);
    },
    createCourse: (shopId: number, data: any) => authFetch(`${API_BASE_URL}/admin/shops/${shopId}/courses`, { method: 'POST', body: JSON.stringify(data) }),
    updateCourse: (shopId: number, courseId: number, data: any) => authFetch(`${API_BASE_URL}/admin/shops/${shopId}/courses/${courseId}`, { method: 'PATCH', body: JSON.stringify(data) }),
    deleteCourse: (shopId: number, courseId: number) => authFetch(`${API_BASE_URL}/admin/shops/${shopId}/courses/${courseId}`, { method: 'DELETE' }),

    getCustomers: (params?: any) => {
      const queryString = params ? new URLSearchParams(params).toString() : '';
      return authFetch(`${API_BASE_URL}/admin/customers?${queryString}`);
    },
    getCustomer: (id: number) => authFetch(`${API_BASE_URL}/admin/customers/${id}`),
    getCustomerRestrictions: (params?: { phone?: string; status?: 'active' | 'inactive' | 'all'; page?: number; size?: number }) => {
      const queryString = params ? new URLSearchParams(
        Object.entries(params).filter(([, value]) => value !== undefined && value !== '').map(([key, value]) => [key, String(value)])
      ).toString() : '';
      return authFetch(`${API_BASE_URL}/admin/customer-restrictions${queryString ? `?${queryString}` : ''}`);
    },
    getCustomerRestriction: (id: number) => authFetch(`${API_BASE_URL}/admin/customer-restrictions/${id}`),
    createCustomerRestriction: (data: { phoneNumber: string; reason: string }) =>
      authFetch(`${API_BASE_URL}/admin/customer-restrictions`, { method: 'POST', body: JSON.stringify(data) }),
    updateCustomerRestriction: (id: number, data: { reason?: string; isActive?: false }) =>
      authFetch(`${API_BASE_URL}/admin/customer-restrictions/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
    deleteCustomerRestriction: (id: number) =>
      authFetch(`${API_BASE_URL}/admin/customer-restrictions/${id}`, { method: 'DELETE' })
  },

  therapist: {
    getProfile: () => authFetch(`${API_BASE_URL}/therapists/me/profile`),
    updateProfile: (data: any) => authFetch(`${API_BASE_URL}/therapists/me/profile`, { method: 'PATCH', body: JSON.stringify(data) }),
    getSchedule: (dateFrom: string, dateTo: string) =>
      authFetch(`${API_BASE_URL}/therapists/me/schedule?dateFrom=${dateFrom}&dateTo=${dateTo}`),
    getBookings: (params?: any) => {
      const queryString = params ? new URLSearchParams(params).toString() : '';
      return authFetch(`${API_BASE_URL}/therapists/bookings?${queryString}`);
    },
    checkinBooking: (id: number) => authFetch(`${API_BASE_URL}/therapists/bookings/${id}/checkin`, { method: 'PATCH' }),
    checkoutBooking: (id: number) => authFetch(`${API_BASE_URL}/therapists/bookings/${id}/checkout`, { method: 'PATCH' })
  }
};
