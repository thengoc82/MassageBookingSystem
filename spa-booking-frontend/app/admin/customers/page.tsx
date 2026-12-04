'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useCallback, useEffect, useState } from 'react';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';

type Customer = { customerId: number; phoneNumber: string; memberRank: string; rewardPoints?: number; visitCount: number; isBlocked: boolean };
type Restriction = {
  restrictionId: number; phoneNumber: string; reason: string; blockedAt: string | null;
  blockedBy: string; isActive: boolean;
};
type Pagination = { page: number; size: number; total: number; totalPages: number };

function AdminCustomers() {
  const { t } = useLocale();
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [restrictions, setRestrictions] = useState<Restriction[]>([]);
  const [pagination, setPagination] = useState<Pagination>({ page: 1, size: 20, total: 0, totalPages: 0 });
  const [status, setStatus] = useState<'active' | 'inactive'>('active');
  const [phoneSearch, setPhoneSearch] = useState('');
  const [appliedPhone, setAppliedPhone] = useState('');
  const [page, setPage] = useState(1);
  const [phoneNumber, setPhoneNumber] = useState('');
  const [reason, setReason] = useState('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editReason, setEditReason] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    const [customerResult, restrictionResult] = await Promise.all([
      api.admin.getCustomers(),
      api.admin.getCustomerRestrictions({ phone: appliedPhone, status, page, size: 20 }),
    ]);
    setCustomers(customerResult.data || []);
    setRestrictions(restrictionResult.data || []);
    setPagination(restrictionResult.pagination);
  }, [appliedPhone, status, page]);

  useEffect(() => {
    let active = true;
    Promise.all([
      api.admin.getCustomers(),
      api.admin.getCustomerRestrictions({ phone: appliedPhone, status, page, size: 20 }),
    ]).then(([customerResult, restrictionResult]) => {
      if (!active) return;
      setCustomers(customerResult.data || []);
      setRestrictions(restrictionResult.data || []);
      setPagination(restrictionResult.pagination);
    }).catch((failure: Error) => {
      if (active) setError(failure.message);
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [appliedPhone, status, page]);

  const addRestriction = async (event: React.FormEvent) => {
    event.preventDefault();
    if (saving) return;
    setSaving(true);
    setError('');
    try {
      await api.admin.createCustomerRestriction({ phoneNumber: phoneNumber.trim(), reason: reason.trim() });
      setPhoneNumber('');
      setReason('');
      setPhoneSearch('');
      setAppliedPhone('');
      setStatus('active');
      setPage(1);
      if (appliedPhone === '' && status === 'active' && page === 1) await load();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not block customer');
    } finally { setSaving(false); }
  };

  const saveReason = async (event: React.FormEvent) => {
    event.preventDefault();
    if (editingId === null || saving) return;
    setSaving(true);
    setError('');
    try {
      await api.admin.updateCustomerRestriction(editingId, { reason: editReason.trim() });
      setEditingId(null);
      await load();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not update reason');
    } finally { setSaving(false); }
  };

  const removeRestriction = async (restriction: Restriction) => {
    if (saving || !window.confirm(t('Remove {phone} from the NG List?', { phone: restriction.phoneNumber }))) return;
    setSaving(true);
    setError('');
    try {
      await api.admin.deleteCustomerRestriction(restriction.restrictionId);
      await load();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not remove restriction');
    } finally { setSaving(false); }
  };

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="flex-1 p-8 space-y-8">
        <h1 className="text-3xl font-bold text-espresso">{t("Customers and NG List")}</h1>
        {error && <div role="alert" className="rounded-lg border border-booked/30 bg-booked-soft p-3 text-booked-deep">{t(error)}</div>}

        <section aria-label={t("Add NG List entry")} className="bg-ivory rounded-xl shadow border border-line p-6">
          <h2 className="text-xl font-semibold text-espresso mb-4">{t("Block a customer")}</h2>
          <form onSubmit={addRestriction} className="grid gap-4 md:grid-cols-[minmax(12rem,1fr)_minmax(16rem,2fr)_auto] items-end">
            <label className="text-sm text-espresso">{t("Customer phone")}<input className="mt-1 block w-full rounded-lg border border-line px-3 py-2" value={phoneNumber} onChange={e => setPhoneNumber(e.target.value)} required />
            </label>
            <label className="text-sm text-espresso">{t("Reason")}<input className="mt-1 block w-full rounded-lg border border-line px-3 py-2" value={reason} onChange={e => setReason(e.target.value)} required />
            </label>
            <button type="submit" disabled={saving} className="rounded-lg bg-bronze px-5 py-2 text-white disabled:opacity-50">{t("Add to NG List")}</button>
          </form>
          <p className="mt-2 text-sm text-ink-soft">{t("The customer must already exist.")}</p>
        </section>

        <section aria-label={t("NG List entries")} className="bg-ivory rounded-xl shadow border border-line p-6">
          <div className="flex flex-wrap items-end justify-between gap-4 mb-5">
            <div>
              <h2 className="text-xl font-semibold text-espresso">{t("NG List entries")}</h2>
              <p className="text-sm text-ink-soft">{t("Active entries prevent new bookings. Removed entries remain in history.")}</p>
            </div>
            <form onSubmit={event => { event.preventDefault(); setPage(1); setAppliedPhone(phoneSearch.trim()); if (appliedPhone === phoneSearch.trim() && page === 1) void load().catch((failure: Error) => setError(failure.message)); }} className="flex gap-2 items-end">
              <label className="text-sm text-espresso">{t("Search phone")}<input className="mt-1 block rounded-lg border border-line px-3 py-2" value={phoneSearch} onChange={e => setPhoneSearch(e.target.value)} />
              </label>
              <button type="submit" className="rounded-lg border border-line px-4 py-2">{t("Search")}</button>
            </form>
          </div>
          <div className="flex gap-2 mb-4" role="group" aria-label={t("Restriction status")}>
            <button type="button" aria-pressed={status === 'active'} onClick={() => { setStatus('active'); setPage(1); }} className={`rounded-lg px-4 py-2 ${status === 'active' ? 'bg-bronze text-white' : 'bg-bronze-soft text-espresso'}`}>{t("Active")}</button>
            <button type="button" aria-pressed={status === 'inactive'} onClick={() => { setStatus('inactive'); setPage(1); }} className={`rounded-lg px-4 py-2 ${status === 'inactive' ? 'bg-bronze text-white' : 'bg-bronze-soft text-espresso'}`}>{t("History")}</button>
          </div>
          {loading ? <p className="text-ink-soft">{t("Loading...")}</p> : restrictions.length === 0 ?
            <p className="text-ink-soft">No {status} {t("NG List entries.")}</p> :
            <div className="space-y-3">
              {restrictions.map(item => <div key={item.restrictionId} className="rounded-lg border border-line p-4">
                <div className="flex flex-wrap justify-between gap-3">
                  <div>
                    <div className="font-semibold text-espresso">{item.phoneNumber}</div>
                    <div className="text-sm text-espresso mt-1">{item.reason}</div>
                    <div className="text-xs text-ink-soft mt-2">By {item.blockedBy} · {item.blockedAt ? new Date(item.blockedAt).toLocaleString() : 'Date unavailable'}</div>
                  </div>
                  <div className="flex gap-2 items-start">
                    <button type="button" onClick={() => { setEditingId(item.restrictionId); setEditReason(item.reason); }} className="rounded-lg border border-line px-3 py-1.5 text-sm">{t("Edit reason")}</button>
                    {item.isActive && <button type="button" onClick={() => removeRestriction(item)} disabled={saving} className="rounded-lg border border-booked/30 px-3 py-1.5 text-sm text-booked-deep disabled:opacity-50">{t("Remove")}</button>}
                  </div>
                </div>
                {editingId === item.restrictionId && <form onSubmit={saveReason} className="flex gap-2 mt-4">
                  <label className="flex-1 text-sm text-espresso">{t("Updated reason")}<input className="mt-1 block w-full rounded-lg border border-line px-3 py-2" value={editReason} onChange={e => setEditReason(e.target.value)} required />
                  </label>
                  <button type="submit" disabled={saving} className="self-end rounded-lg bg-bronze px-4 py-2 text-white disabled:opacity-50">{t("Save")}</button>
                  <button type="button" onClick={() => setEditingId(null)} className="self-end rounded-lg border border-line px-4 py-2">{t("Cancel")}</button>
                </form>}
              </div>)}
            </div>}
          <div className="flex items-center justify-between mt-5 text-sm text-ink-soft">
            <span>{pagination.total} {t("entries · Page")}{pagination.page} of {Math.max(1, pagination.totalPages)}</span>
            <div className="flex gap-2">
              <button type="button" disabled={page <= 1} onClick={() => { setLoading(true); setPage(page - 1); }} className="rounded border px-3 py-1 disabled:opacity-40">{t("Previous")}</button>
              <button type="button" disabled={page >= pagination.totalPages} onClick={() => { setLoading(true); setPage(page + 1); }} className="rounded border px-3 py-1 disabled:opacity-40">{t("Next")}</button>
            </div>
          </div>
        </section>

        <section aria-label={t("Customers")}>
          <h2 className="text-xl font-semibold text-espresso mb-4">{t("Customers")}</h2>
          <div className="space-y-3">
            {customers.map(customer => <div key={customer.customerId} className="bg-ivory rounded-lg shadow border border-line p-4 flex justify-between items-center">
              <div>
                <div className="font-semibold text-espresso">{customer.phoneNumber}</div>
                <div className="text-xs text-ink-soft">{t("Rank:")} {t(customer.memberRank)} · {t("Reward Points")}: {customer.rewardPoints ?? 0} {t("· Visits:")} {customer.visitCount}</div>
              </div>
              <span className={`px-3 py-1 rounded-full text-xs ${customer.isBlocked ? 'bg-booked-soft text-booked-deep' : 'bg-free-soft text-free'}`}>
                {customer.isBlocked ? 'Blocked' : 'Active'}
              </span>
            </div>)}
          </div>
        </section>
      </main>
    </div>
  );
}

export default function Page() {
  return <RequireAuth allowedRoles={['admin']}><AdminCustomers /></RequireAuth>;
}
