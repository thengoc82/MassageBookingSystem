'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useEffect } from 'react';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';

function AdminTherapists() {
  const { t } = useLocale();
  const translate = t;
  const [shops, setShops] = useState<any[]>([]);
  const [shopId, setShopId] = useState<number | ''>('');
  const [therapists, setTherapists] = useState<any[]>([]);
  const [courses, setCourses] = useState<any[]>([]);
  const [saveError, setSaveError] = useState('');
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState({ name: '', gender: 'Female', phoneNumber: '', username: '', password: '' });

  useEffect(() => {
    api.admin.getShops().then(res => {
      const list = res.data?.data || res.data || [];
      setShops(list);
      if (list.length) setShopId(list[0].shopId || list[0].id);
    }).catch(() => {});
  }, []);

  const load = async () => {
    if (!shopId) return;
    try {
      const res = await api.admin.getTherapists(Number(shopId));
      setTherapists(res.data?.data || res.data || []);
    } catch (e) { /* ignore */ } finally { setLoading(false); }
  };

  useEffect(() => { load(); }, [shopId]);
  useEffect(() => {
    if (!shopId) return;
    api.admin.getCourses(Number(shopId)).then(res => setCourses(res.data?.data || res.data || [])).catch(() => setSaveError('Could not load courses.'));
  }, [shopId]);

  const saveQualifications = async (therapist: any) => {
    try {
      setSaveError('');
      await api.admin.updateTherapistQualifications(Number(shopId), therapist.therapistId, {
        courseIds: therapist.courseIds || [],
        experienceYears: therapist.experienceYears == null || therapist.experienceYears === '' ? null : Number(therapist.experienceYears),
        specialties: therapist.specialties || null,
      });
      await load();
    } catch (error: any) { setSaveError(error.message || 'Could not save qualifications.'); }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.admin.createTherapist(Number(shopId), form);
      setForm({ name: '', gender: 'Female', phoneNumber: '', username: '', password: '' });
      load();
    } catch (e: any) { alert(e.message); }
  };

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="flex-1 p-8">
        <h1 className="text-3xl font-bold text-gray-900 mb-6">{t("Therapists")}</h1>

        <div className="mb-4">
          <label className="text-sm text-gray-600 mr-2">{t("Shop:")}</label>
          <select value={shopId} onChange={e => setShopId(Number(e.target.value))} className="border rounded-lg px-3 py-2 text-sm">
            {shops.map((s: any) => <option key={s.shopId || s.id} value={s.shopId || s.id}>{s.shopName}</option>)}
          </select>
        </div>

        <form onSubmit={handleCreate} className="bg-white rounded-xl shadow border border-gray-200 p-6 mb-6 grid md:grid-cols-2 gap-4">
          <input placeholder={t("Name")} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} className="border rounded-lg px-3 py-2 text-sm" required />
          <select value={form.gender} onChange={e => setForm({ ...form, gender: e.target.value })} className="border rounded-lg px-3 py-2 text-sm">
            <option value="Female">{t("Female")}</option>
            <option value="Male">{t("Male")}</option>
          </select>
          <input placeholder={t("Phone Number")} value={form.phoneNumber} onChange={e => setForm({ ...form, phoneNumber: e.target.value })} className="border rounded-lg px-3 py-2 text-sm" />
          <input placeholder={t("Username (login)")} value={form.username} onChange={e => setForm({ ...form, username: e.target.value })} className="border rounded-lg px-3 py-2 text-sm" required />
          <input placeholder={t("Password")} type="password" value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} className="border rounded-lg px-3 py-2 text-sm" required />
          <button type="submit" className="md:col-span-2 bg-[#1F2B2A] text-white py-2.5 rounded-lg hover:bg-[#1a2a6b]">{t("Create Therapist")}</button>
        </form>

        {saveError && <p role="alert" className="mb-3 text-red-700">{t(saveError)}</p>}
        {loading ? <div className="text-gray-400">{t("Loading...")}</div> : (
          <div className="space-y-3">
            {therapists.map((t: any) => (
              <div key={t.therapistId || t.id} className="bg-white rounded-lg shadow border border-gray-200 p-4">
                <div className="font-semibold text-gray-900">{t.name}</div>
                <div className="text-sm text-gray-600">{translate(t.gender)} · {t.phoneNumber || '—'}</div>
                <div className="text-xs text-gray-400 mt-1">{translate(t.status)} · @{t.username || translate('no login')}</div>
                <fieldset className="mt-3"><legend className="text-sm font-semibold">{translate('Qualified courses')}</legend>
                  <div className="mt-2 flex flex-wrap gap-3">{courses.map(course => <label key={course.courseId} className="text-sm">
                    <input type="checkbox" checked={(t.courseIds || []).includes(course.courseId)} onChange={event => setTherapists(current => current.map(item => item.therapistId === t.therapistId
                      ? { ...item, courseIds: event.target.checked ? [...(item.courseIds || []), course.courseId] : (item.courseIds || []).filter((id: number) => id !== course.courseId) } : item))} /> {course.courseName}
                  </label>)}</div>
                </fieldset>
                <div className="mt-3 flex flex-wrap gap-2">
                  <input aria-label={translate('Years of experience')} type="number" min="0" placeholder={translate('Years of experience')} value={t.experienceYears ?? ''} onChange={event => setTherapists(current => current.map(item => item.therapistId === t.therapistId ? { ...item, experienceYears: event.target.value } : item))} className="rounded border px-2 py-1 text-sm" />
                  <input aria-label={translate('Specialties')} placeholder={translate('Specialties')} value={t.specialties || ''} onChange={event => setTherapists(current => current.map(item => item.therapistId === t.therapistId ? { ...item, specialties: event.target.value } : item))} className="rounded border px-2 py-1 text-sm" />
                  <button type="button" onClick={() => void saveQualifications(t)} className="rounded bg-[#1F2B2A] px-3 py-1 text-sm text-white">{translate('Save qualifications')}</button>
                </div>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

export default function Page() {
  return (
    <RequireAuth allowedRoles={['admin']}>
      <AdminTherapists />
    </RequireAuth>
  );
}
