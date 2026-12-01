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
  status: 'Booked' | 'CheckedIn' | 'CheckedOut' | 'Cancelled';
  therapistId?: number;
  therapistName?: string;
  therapistAssignments?: TherapistAssignment[];
  services?: BookingServiceDetail[];
  addOns?: BookingServiceDetail[];
  preferences?: Record<string, unknown>;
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
