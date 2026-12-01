'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useCallback, useEffect, useState } from 'react';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';
import type { Bed } from '@/types';

const inputClass = 'rounded-lg border border-line bg-ivory px-3 py-2 text-sm text-espresso';
const primaryButton = 'rounded-lg bg-bronze px-4 py-2 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50';
const secondaryButton = 'rounded-lg border border-line bg-ivory px-3 py-1.5 text-sm text-espresso hover:bg-bronze-soft disabled:opacity-50';

function AdminBeds() {
  const { t } = useLocale();
  const [shops, setShops] = useState<{ shopId: number; shopName: string }[]>([]);
  const [shopId, setShopId] = useState<number | ''>('');
  const [beds, setBeds] = useState<Bed[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [newName, setNewName] = useState('');
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editName, setEditName] = useState('');

  useEffect(() => {
    api.admin.getShops().then(res => {
      const list = res.data?.data || res.data || [];
      setShops(list);
      if (list.length) setShopId(list[0].shopId);
      else setLoading(false);
    }).catch(() => { setError('Could not load shops.'); setLoading(false); });
  }, []);

  const load = useCallback(async () => {
    if (!shopId) return;
    setLoading(true);
    try {
      const res = await api.admin.getBeds(Number(shopId));
      setBeds(res.data?.data || res.data || []);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Could not load beds.');
    } finally { setLoading(false); }
  }, [shopId]);

  useEffect(() => { void load(); }, [load]);

  async function run(action: () => Promise<unknown>) {
    setSaving(true);
    setError('');
    try {
      await action();
      await load();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Could not save the bed.');
    } finally { setSaving(false); }
  }

  const activeCount = beds.filter(bed => bed.status === 'active').length;

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="flex-1 space-y-6 p-8">
        <div>
          <h1 className="text-3xl font-bold text-espresso">{t("Beds")}</h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-soft">
            {t("Every guest in a booking needs a free therapist and a free bed. A shop with no active beds does not limit bookings by beds.")}
          </p>
        </div>

        <div>
          <label htmlFor="bed-shop" className="mr-2 text-sm text-ink-soft">{t("Shop:")}</label>
          <select id="bed-shop" value={shopId} onChange={e => setShopId(Number(e.target.value))} className={inputClass}>
            {shops.map(shop => <option key={shop.shopId} value={shop.shopId}>{shop.shopName}</option>)}
          </select>
        </div>

        <form
          onSubmit={event => {
            event.preventDefault();
            const name = newName.trim();
            if (!name || !shopId) return;
            void run(async () => { await api.admin.createBed(Number(shopId), { name }); setNewName(''); });
          }}
          className="flex flex-wrap items-end gap-3 rounded-xl border border-line bg-ivory p-5"
        >
          <label className="text-sm text-espresso">
            {t("Bed name")}
            <input value={newName} onChange={e => setNewName(e.target.value)} placeholder={t("e.g. Bed 5")} className={`${inputClass} mt-1 block`} required />
          </label>
          <button type="submit" disabled={saving || !shopId} className={primaryButton}>{t("Add bed")}</button>
        </form>

        {error && <p role="alert" className="rounded-lg border border-booked/30 bg-booked-soft p-3 text-sm text-booked-deep">{t(error)}</p>}

        <section aria-label={t("Bed list")} className="rounded-xl border border-line bg-ivory p-5">
          <h2 className="mb-1 text-xl font-semibold text-espresso">{t("Bed list")}</h2>
          <p className="mb-4 text-sm text-ink-soft">{t("{count} active beds", { count: activeCount })}</p>
          {loading ? <p className="text-ink-soft">{t("Loading...")}</p> : beds.length === 0 ? (
            <p className="text-ink-soft">{t("No beds yet. Add the first bed for this shop.")}</p>
          ) : (
            <ul className="divide-y divide-line">
              {beds.map(bed => (
                <li key={bed.bedId} className="flex flex-wrap items-center gap-3 py-3">
                  {editingId === bed.bedId ? (
                    <form
                      className="flex flex-wrap items-center gap-2"
                      onSubmit={event => {
                        event.preventDefault();
                        const name = editName.trim();
                        if (!name) return;
                        void run(async () => { await api.admin.updateBed(bed.bedId, { name }); setEditingId(null); });
                      }}
                    >
                      <input aria-label={t("Bed name")} value={editName} onChange={e => setEditName(e.target.value)} className={inputClass} required />
                      <button type="submit" disabled={saving} className={primaryButton}>{t("Save")}</button>
                      <button type="button" onClick={() => setEditingId(null)} className={secondaryButton}>{t("Cancel")}</button>
                    </form>
                  ) : (
                    <>
                      <span className="min-w-[8rem] font-semibold text-espresso">{bed.name}</span>
                      <span className={`rounded-full px-3 py-1 text-xs font-medium ${bed.status === 'active' ? 'bg-free-soft text-free' : 'bg-off text-ink-soft'}`}>
                        {t(bed.status === 'active' ? 'Active' : 'Inactive')}
                      </span>
                      <div className="ml-auto flex flex-wrap gap-2">
                        <button type="button" onClick={() => { setEditingId(bed.bedId); setEditName(bed.name); }} className={secondaryButton}>{t("Rename")}</button>
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => void run(() => api.admin.updateBed(bed.bedId, { status: bed.status === 'active' ? 'inactive' : 'active' }))}
                          className={secondaryButton}
                        >
                          {t(bed.status === 'active' ? 'Deactivate' : 'Activate')}
                        </button>
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => { if (window.confirm(t("Delete this bed?"))) void run(() => api.admin.deleteBed(bed.bedId)); }}
                          className="rounded-lg border border-booked/30 px-3 py-1.5 text-sm text-booked-deep hover:bg-booked-soft disabled:opacity-50"
                        >
                          {t("Delete")}
                        </button>
                      </div>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      </main>
    </div>
  );
}

export default function Page() {
  return (
    <RequireAuth allowedRoles={['admin']}>
      <AdminBeds />
    </RequireAuth>
  );
}
