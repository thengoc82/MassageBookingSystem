export interface Shop {
  shopId: number;
  shopName: string;
  address: string;
  phoneNumber: string;
  status: string;
  openTime: string;
  closeTime: string;
  imageUrl?: string | null;
  description?: string | null;
  /** Active beds at this branch; 0 means the bed limit is not enforced. */
  bedCount?: number;
}

export interface CourseDuration {
  duration: number;
  price: number;
}

export interface Course {
  courseId: number;
  courseName: string;
  durations: CourseDuration[];
  courseType: 'main' | 'addon';
  status?: string;
}

export interface TimeSlot {
  startTime: string;
  endTime: string;
  availableCapacity: number;
  availableTherapistIds?: number[];
  /** null when the shop has no beds configured (bed limit not enforced). */
  availableBedCount?: number | null;
}

export interface TherapistInfo {
  therapistId: number;
  name: string;
  gender: string;
  photoUrl?: string | null;
  experienceYears?: number | null;
  specialties?: string | null;
  languages?: string | null;
  bio?: string | null;
}

export interface AdminTherapist extends TherapistInfo {
  phoneNumber?: string | null;
  employeeCode?: string | null;
  username?: string | null;
  status: string;
  shopId: number;
  courseIds: number[];
}

export interface Bed {
  bedId: number;
  shopId: number;
  name: string;
  status: 'active' | 'inactive';
}

export interface BedAvailability extends Bed {
  isAvailable: boolean;
}

export interface ShiftWindow {
  startTime: string;
  endTime: string;
}

export interface Interval {
  startTime: string;
  endTime: string;
}

export interface SuggestedSlot {
  date: string;
  startTime: string;
  endTime: string;
  availableCapacity: number;
  availableTherapists: { therapistId: number; name: string }[];
}

export interface Therapist {
  therapistId: number;
  name: string;
  gender: string;
  isAvailable: boolean;
}

export interface BookingService {
  personIndex: number;
  courseId: number;
}

export type BookingStatus =
  | 'PENDING_PAYMENT'
  | 'CONFIRMED'
  | 'CHECKED_IN'
  | 'IN_SERVICE'
  | 'COMPLETED'
  | 'CANCELLED'
  | 'NO_SHOW'
  | 'EXPIRED'
  | 'Booked'
  | 'CheckedIn'
  | 'CheckedOut'
  | 'Cancelled';

export type HoldStatus = 'ACTIVE' | 'CONVERTED' | 'RELEASED' | 'EXPIRED';
export type PaymentAttemptStatus = 'PENDING' | 'PAID' | 'FAILED' | 'EXPIRED' | 'REFUND_PENDING' | 'REFUNDED';

export interface AppointmentHold {
  holdId: number;
  holdUid: string;
  bookingId: number;
  shopId: number;
  bookingDate: string;
  startAt: string;
  endAt: string;
  numberOfPeople: number;
  status: HoldStatus;
  createdAt: string;
  expiresAt: string;
  convertedAt?: string | null;
  releasedAt?: string | null;
}

export interface PaymentAttempt {
  paymentId: number;
  bookingId?: number | null;
  packageId?: number | null;
  holdId?: number | null;
  transactionRef: string;
  amount: number;
  currency: string;
  status: PaymentAttemptStatus;
  attemptNumber: number;
  qrPayload: string;
  failureReason?: string | null;
  simulated: boolean;
  disclaimer: string;
  createdAt: string;
  processedAt?: string | null;
  expiresAt: string;
}

export interface ItemizedCourse {
  courseId: number;
  courseName: string;
  courseType: 'main' | 'addon';
  duration: number;
  unitPrice: number;
  guests: number;
  subtotal: number;
}

export interface Booking {
  bookingId: number;
  bookingCode: string;
  shopId: number;
  shopName?: string;
  phoneNumber: string;
  bookingDate: string;
  startTime: string;
  endTime: string;
  numberOfPeople: number;
  status: BookingStatus;
  originalAmount?: number | null;
  loyaltyRank?: string | null;
  discountPercent?: number;
  discountAmount?: number;
  finalAmount?: number | null;
  totalAmount?: number | null;
  amountDue?: number;
  currency?: string;
  paymentMethod?: 'QR' | 'PAY_AT_COUNTER' | null;
  paymentStatus?: PaymentStatus | null;
  customerName?: string | null;
  itemizedCourses?: ItemizedCourse[];
  hold?: AppointmentHold | null;
  payment?: PaymentAttempt | null;
  therapistId?: number;
  therapistName?: string;
  therapistAssignments?: TherapistAssignment[];
  services?: BookingServiceDetail[];
  addOns?: BookingServiceDetail[];
  preferences?: Record<string, unknown>;
  lateCancel?: boolean;
}

export interface BookingQuote {
  originalAmount: number;
  loyaltyRank: string;
  discountPercent: number;
  discountAmount: number;
  finalAmount: number;
  currency: string;
}

export type PaymentStatus = 'unpaid' | 'pending' | 'paid' | 'refunded' | 'package';
export type PaymentMethod = 'cash' | 'qr' | 'PAY_AT_COUNTER' | 'QR';

export interface BillLine {
  personIndex: number;
  courseId: number;
  name: string;
  kind: 'main' | 'addon';
  duration: number | null;
  price: number;
}

export interface BankDetails {
  bankName: string;
  accountNumber: string;
  accountHolder: string;
  transferContent: string;
  amount: number;
  qrImageUrl?: string;
}

export interface Bill {
  status: PaymentStatus;
  provisional: boolean;
  billNumber: string | null;
  booking: {
    bookingId: number; bookingCode: string; status: Booking['status']; bookingDate: string;
    startTime: string; endTime: string; numberOfPeople: number; phoneNumber: string;
    customerName?: string | null;
    shopName: string | null; shopAddress: string | null;
  };
  lines: BillLine[];
  subtotal: number;
  tier: string | null;
  tierDiscount: number;
  pointsUsed: number;
  pointsDiscount: number;
  amount: number;
  method: PaymentMethod | null;
  paymentMethod?: 'QR' | 'PAY_AT_COUNTER' | null;
  paidAt: string | null;
  earned: { rewardPoints: number; tierPoints: number } | null;
  payment: {
    paymentId: number; method: PaymentMethod; paymentMethod?: 'QR' | 'PAY_AT_COUNTER' | null;
    status: string; amount: number; reference: string;
    billNumber: string | null; confirmedBy?: string | null; paidAt: string | null; refundedAt: string | null; bank?: BankDetails;
  } | null;
}

export interface PaymentQuote {
  subtotal: number;
  tier: string;
  tierDiscountPercent: number;
  tierDiscount: number;
  pointsBalance: number;
  maxPoints: number;
  pointsUsed: number;
  pointsDiscount: number;
  amount: number;
  willEarnRewardPoints: number;
  willEarnTierPoints: number;
}

export interface LoyaltySummary {
  customerId: number | null;
  rank: string;
  discountPercent: number;
  earnMultiplier: number;
  rewardPoints: number;
  rewardPointValue: number;
  expiringSoonPoints: number;
  tierPoints: number;
  spendLast12Months: number;
  nextRank: { name: string; spendNeeded: number } | null;
  recent?: { kind: 'earn' | 'redeem' | 'reverse_earn' | 'restore_redeem'; rewardPoints: number; spend: number; createdAt: string | null }[];
}

export interface PaymentInvoice {
  booking: Booking;
  hold: AppointmentHold | null;
  payment: PaymentAttempt | null;
  paymentHistory: PaymentAttempt[];
  simulated: boolean;
  disclaimer: string;
  idempotentReplay?: boolean;
}

export interface TherapistAssignment {
  personIndex: number;
  therapistId: number;
  therapistName: string;
  bedId?: number | null;
  bedName?: string | null;
}

export interface BookingServiceDetail {
  personIndex: number;
  courseId: number;
  courseName?: string;
}

export interface BookingFormData {
  shopId: number;
  bookingDate: string;
  startTime: string;
  endTime: string;
  duration: number;
  numberOfPeople: number;
  courseId: number;
  addOnCourseIds?: number[];
  services: BookingService[];
  addOns?: BookingService[];
}

export type TherapistPreferenceType = 'no_preference' | 'specific' | 'gender';

export interface PackagePlan {
  planId?: number;
  name?: string;
  description?: string;
  packageType?: 'standard' | 'daily' | 'weekly';
  isActive?: boolean;
  days: number;
  discountPercent: number;
  bonusTickets: number;
  baseDayPrice: number;
  price: number;
  dayPrice: number;
  sessionMinutes: number;
  sessionsPerWeek?: number;
  fixedWeekday?: number | null;
  fixedTime?: string | null;
  durationValue?: number | null;
  durationUnit?: 'weeks' | 'months' | null;
  shopId?: number | null;
  shopName?: string | null;
  courseId?: number | null;
  courseName?: string | null;
  serviceDuration?: number;
  cancelDeadlineHours?: number;
  allowMakeup?: boolean;
  maxMakeupSessions?: number;
  expireUnusedSessions?: boolean;
}

export interface WeeklyScheduleOccurrence {
  date: string;
  time: string;
  available: boolean;
  reason?: string;
}

export interface WeeklySchedulePreview {
  planId: number;
  shopId: number;
  courseId: number;
  startDate: string;
  endDate: string;
  fixedWeekday: number;
  fixedTime: string;
  serviceDuration: number;
  totalSessions: number;
  allAvailable: boolean;
  occurrences: WeeklyScheduleOccurrence[];
  unavailableDates: { date: string; reason: string }[];
}

export interface PackageBooking {
  bookingId: number; bookingCode: string; bookingDate: string; startTime: string;
  status: Booking['status']; kind: 'daily' | 'ticket' | 'weekly' | 'makeup' | null; lateCancel: boolean;
  therapistId?: number | null; therapistName?: string | null; canCancel?: boolean;
}

export interface PackagePaymentInvoice {
  package: MembershipPackage;
  payment: PaymentAttempt | null;
  paymentHistory: PaymentAttempt[];
  simulated: boolean;
  disclaimer: string;
  idempotentReplay?: boolean;
}

export interface MembershipPackage {
  packageId: number;
  planId?: number | null;
  planName?: string | null;
  planDescription?: string | null;
  packageType?: 'standard' | 'daily' | 'weekly';
  code: string;
  phoneNumber: string;
  customerName?: string | null;
  shopId: number;
  shopName?: string | null;
  courseId: number;
  courseName: string | null;
  planDays: number;
  totalSessions?: number;
  slotTime: string;
  fixedWeekday?: number | null;
  durationValue?: number | null;
  durationUnit?: 'weeks' | 'months' | null;
  serviceDuration?: number;
  therapistId: number | null;
  therapistGender: string | null;
  startDate: string;
  endDate: string;
  createdAt?: string | null;
  activatedAt?: string | null;
  discountPercent: number;
  price: number;
  dayPrice: number;
  status: 'pending' | 'active' | 'cancelled' | 'completed' | 'expired';
  paid: boolean;
  paymentStatus?: 'PAID' | 'UNPAID';
  paymentMethod: PaymentMethod | null;
  paidAt?: string | null;
  confirmedBy?: string | null;
  cancelDeadlineHours?: number;
  allowMakeup?: boolean;
  maxMakeupSessions?: number;
  makeupSessionsUsed?: number;
  makeupCredits?: number;
  expireUnusedSessions?: boolean;
  paymentAttempt?: PaymentAttempt | null;
  payment?: {
    paymentId: number;
    method: string;
    status: string;
    amount: number;
    billNumber: string | null;
    confirmedBy?: string | null;
    paidAt: string | null;
  } | null;
  bonusTicketsTotal: number;
  bonusTicketsLeft: number;
  holdDaysUsed: number;
  holdDaysLeft: number;
  canTransfer: boolean;
  usedDays: number;
  remainingDays: number;
  refundAmount: number | null;
  refundIfCancelledNow?: number;
  skippedDates: string[];
  bank?: BankDetails;
  bookings?: PackageBooking[];
}

export interface CustomerProfile {
  phones: { phoneNumber: string; isOwner: boolean }[];
  maxPhones: number;
}

export interface StaffTransferSuggestion {
  therapistId: number; name: string; gender: string; fromShopId: number; fromShopName: string | null; travelMinutes: number;
}

export interface StaffTransfer {
  transferId: number; therapistId: number; therapistName: string; therapistGender: string;
  fromShopId: number; fromShopName: string | null; toShopId: number; toShopName: string | null;
  date: string; startTime: string; endTime: string; travelMinutes: number;
  endDate?: string; reason?: string; courseId?: number | null;
  period?: 'active' | 'upcoming' | 'completed';
  status: 'pending' | 'approved' | 'rejected' | 'cancelled' | 'expired';
  holdExpiresAt: string | null; requestedBy: string | null; decidedBy: string | null;
}
