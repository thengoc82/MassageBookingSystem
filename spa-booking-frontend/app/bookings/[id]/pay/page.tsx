'use client';

import { use } from 'react';
import InvoicePaymentView from '@/components/payment/InvoicePaymentView';

export default function BookingPaymentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <main className="min-h-screen bg-cream px-4 py-8 sm:py-12">
      <InvoicePaymentView bookingId={Number(id)} />
    </main>
  );
}
