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
export type PaymentStatus = 'PENDING' | 'PAID' | 'FAILED' | 'EXPIRED' | 'REFUND_PENDING' | 'REFUNDED';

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
  bookingId: number;
  holdId?: number | null;
  transactionRef: string;
  amount: number;
  currency: string;
  status: PaymentStatus;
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
  totalAmount?: number | null;
  currency?: string;
  paymentStatus?: PaymentStatus | null;
  itemizedCourses?: ItemizedCourse[];
  hold?: AppointmentHold | null;
  payment?: PaymentAttempt | null;
  therapistId?: number;
  therapistName?: string;
  therapistAssignments?: TherapistAssignment[];
  services?: BookingServiceDetail[];
  addOns?: BookingServiceDetail[];
  preferences?: Record<string, unknown>;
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
