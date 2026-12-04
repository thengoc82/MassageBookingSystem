/** Tailwind classes for a booking status badge on the warm spa theme. */
export function statusBadgeClass(status: string): string {
  switch (status) {
    case 'PENDING_PAYMENT': return 'bg-nobed-soft text-espresso';
    case 'CONFIRMED':
    case 'Booked': return 'bg-bronze-soft text-bronze-deep';
    case 'CHECKED_IN':
    case 'IN_SERVICE':
    case 'CheckedIn': return 'bg-free-soft text-free';
    case 'COMPLETED':
    case 'CheckedOut': return 'bg-off text-ink-soft';
    case 'CANCELLED':
    case 'NO_SHOW':
    case 'EXPIRED':
    case 'Cancelled': return 'bg-booked-soft text-booked-deep';
    default: return 'bg-off text-ink-soft';
  }
}
