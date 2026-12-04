'use client';

import { use } from 'react';
import PackagePaymentView from '@/components/payment/PackagePaymentView';

export default function PackagePaymentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <main className="min-h-screen bg-cream px-4 py-8 sm:py-12">
      <PackagePaymentView packageId={Number(id)} />
    </main>
  );
}
