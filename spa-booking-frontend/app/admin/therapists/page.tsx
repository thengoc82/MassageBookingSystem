'use client';
import { useLocale } from "@/contexts/LocaleContext";

import { useState, useEffect } from 'react';
import RequireAuth from '@/components/RequireAuth';
import AdminSidebar from '@/components/AdminSidebar';
import { api } from '@/lib/api';

const inputClass = 'rounded-lg border border-line bg-ivory px-3 py-2 text-sm text-espresso';
const smallInput = 'rounded border border-line bg-ivory px-2 py-1 text-sm text-espresso';

const emptyForm = {
  name: '', gender: 'Female', phoneNumber: '', username: '', password: '',
  employeeCode: '', photoUrl: '', experienceYears: '', specialties: '', languages: '', bio: '',
};

interface ProfileDraft {
  name: string; gender: string; status: string; phoneNumber: string; employeeCode: string;
  photoUrl: string; languages: string; bio: string; password: string;
}

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map(part => part[0]?.toUpperCase()).join('');
}

function PhotoPicker({ onUploaded, label }: { onUploaded: (url: string) => void; label: string }) {
  const { t } = useLocale();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function pick(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    setBusy(true); setError('');
    try { onUploaded((await api.admin.uploadStaffPhoto(file)).data.photoUrl); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not upload the photo.'); }
    finally { setBusy(false); }
  }
  return (
    <label className="block text-sm text-espresso">{label}
      <input type="file" accept="image/jpeg,image/png,image/webp" onChange={pick} disabled={busy} className="mt-1 block w-full text-sm" />
      {busy && <span className="text-xs text-ink-soft">{t('Uploading...')}</span>}
      {error && <span role="alert" className="block text-xs text-booked-deep">{t(error)}</span>}
    </label>
  );
}

function Avatar({ url, name, size = 56 }: { url?: string | null; name: string; size?: number }) {
  const style = { width: size, height: size };
  if (url) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={url} alt="" style={style} className="shrink-0 rounded-full object-cover object-top" />;
  }
  return <span aria-hidden="true" style={style} className="flex shrink-0 items-center justify-center rounded-full bg-bronze-soft font-semibold text-bronze-deep">{initials(name)}</span>;
}

function AdminTherapists() {
  const { t } = useLocale();
  const translate = t;
  const [shops, setShops] = useState<any[]>([]);
  const [shopId, setShopId] = useState<number | ''>('');
  const [therapists, setTherapists] = useState<any[]>([]);
  const [courses, setCourses] = useState<any[]>([]);
  const [saveError, setSaveError] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draft, setDraft] = useState<ProfileDraft | null>(null);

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
      setSaveError('');
      const { experienceYears, ...rest } = form;
      await api.admin.createTherapist(Number(shopId), {
        ...rest,
        experienceYears: experienceYears === '' ? undefined : Number(experienceYears),
      });
      setForm(emptyForm);
      load();
    } catch (e: any) { setSaveError(e.message || 'Could not create the therapist.'); }
  };

  const startEdit = (therapist: any) => {
    setEditingId(therapist.therapistId);
    setDraft({
      name: therapist.name || '', gender: therapist.gender || 'Female', status: therapist.status || 'active',
      phoneNumber: therapist.phoneNumber || '', employeeCode: therapist.employeeCode || '',
      photoUrl: therapist.photoUrl || '', languages: therapist.languages || '', bio: therapist.bio || '', password: '',
    });
  };

  const saveProfile = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!draft || editingId === null) return;
    setSaving(true);
    setSaveError('');
    try {
      const { password, ...fields } = draft;
      await api.admin.updateTherapist(editingId, { ...fields, ...(password ? { password } : {}) });
      setEditingId(null);
      setDraft(null);
      await load();
    } catch (error: any) { setSaveError(error.message || 'Could not save the profile.'); }
    finally { setSaving(false); }
  };

  const patchDraft = (patch: Partial<ProfileDraft>) => setDraft(current => (current ? { ...current, ...patch } : current));

  return (
    <div className="flex">
      <AdminSidebar />
      <main className="flex-1 p-8">
        <h1 className="mb-6 text-3xl font-bold text-espresso">{t("Therapists")}</h1>

        <div className="mb-4">
          <label className="mr-2 text-sm text-ink-soft">{t("Shop:")}</label>
          <select value={shopId} onChange={e => setShopId(Number(e.target.value))} className={inputClass}>
            {shops.map((s: any) => <option key={s.shopId || s.id} value={s.shopId || s.id}>{s.shopName}</option>)}
          </select>
        </div>

        <form onSubmit={handleCreate} className="mb-6 grid gap-4 rounded-xl border border-line bg-ivory p-6 md:grid-cols-2">
          <input placeholder={t("Name")} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} className={inputClass} required />
          <select aria-label={t("Gender")} value={form.gender} onChange={e => setForm({ ...form, gender: e.target.value })} className={inputClass}>
            <option value="Female">{t("Female")}</option>
            <option value="Male">{t("Male")}</option>
          </select>
          <input placeholder={t("Phone Number")} value={form.phoneNumber} onChange={e => setForm({ ...form, phoneNumber: e.target.value })} className={inputClass} />
          <input placeholder={t("Employee code")} value={form.employeeCode} onChange={e => setForm({ ...form, employeeCode: e.target.value })} className={inputClass} />
          <input placeholder={t("Username (login)")} value={form.username} onChange={e => setForm({ ...form, username: e.target.value })} className={inputClass} required />
          <input placeholder={t("Password")} type="password" value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} className={inputClass} required />
          <input placeholder={t("Photo URL")} value={form.photoUrl} onChange={e => setForm({ ...form, photoUrl: e.target.value })} className={inputClass} />
          <PhotoPicker label={t("Upload a photo")} onUploaded={url => setForm(current => ({ ...current, photoUrl: url }))} />
          <input placeholder={t("Years of experience")} type="number" min="0" value={form.experienceYears} onChange={e => setForm({ ...form, experienceYears: e.target.value })} className={inputClass} />
          <input placeholder={t("Specialties")} value={form.specialties} onChange={e => setForm({ ...form, specialties: e.target.value })} className={inputClass} />
          <input placeholder={t("Languages")} value={form.languages} onChange={e => setForm({ ...form, languages: e.target.value })} className={inputClass} />
          <textarea placeholder={t("Short bio")} value={form.bio} onChange={e => setForm({ ...form, bio: e.target.value })} rows={2} className={`${inputClass} md:col-span-2`} />
          <button type="submit" className="rounded-lg bg-bronze py-2.5 text-white hover:bg-bronze-deep md:col-span-2">{t("Create Therapist")}</button>
        </form>

        {saveError && <p role="alert" className="mb-3 rounded-lg border border-booked/30 bg-booked-soft p-3 text-sm text-booked-deep">{t(saveError)}</p>}
        {loading ? <div className="text-ink-soft">{t("Loading...")}</div> : (
          <div className="space-y-3">
            {therapists.map((th: any) => (
              <div key={th.therapistId || th.id} className="rounded-lg border border-line bg-ivory p-4">
                <div className="flex items-start gap-4">
                  <Avatar url={th.photoUrl} name={th.name} />
                  <div className="min-w-0 flex-1">
                    <div className="font-semibold text-espresso">{th.name}</div>
                    <div className="text-sm text-ink-soft">{translate(th.gender)} · {th.phoneNumber || '—'}{th.employeeCode ? ` · ${th.employeeCode}` : ''}</div>
                    <div className="mt-1 text-xs text-ink-soft">{translate(th.status)} · @{th.username || translate('no login')}</div>
                    {th.languages && <div className="mt-1 text-xs text-ink-soft">{translate('Languages')}: {th.languages}</div>}
                    {th.bio && <p className="mt-2 text-sm text-espresso">{th.bio}</p>}
                  </div>
                  {editingId !== th.therapistId && (
                    <button type="button" onClick={() => startEdit(th)} className="rounded-lg border border-line px-3 py-1.5 text-sm text-espresso hover:bg-bronze-soft">{translate('Edit profile')}</button>
                  )}
                </div>

                {editingId === th.therapistId && draft && (
                  <form onSubmit={saveProfile} aria-label={translate('Edit profile')} className="mt-4 grid gap-3 border-t border-line pt-4 md:grid-cols-2">
                    <label className="text-sm text-espresso">{translate('Name')}
                      <input value={draft.name} onChange={e => patchDraft({ name: e.target.value })} className={`${inputClass} mt-1 block w-full`} required />
                    </label>
                    <label className="text-sm text-espresso">{translate('Gender')}
                      <select value={draft.gender} onChange={e => patchDraft({ gender: e.target.value })} className={`${inputClass} mt-1 block w-full`}>
                        <option value="Female">{translate('Female')}</option>
                        <option value="Male">{translate('Male')}</option>
                      </select>
                    </label>
                    <label className="text-sm text-espresso">{translate('Phone Number')}
                      <input value={draft.phoneNumber} onChange={e => patchDraft({ phoneNumber: e.target.value })} className={`${inputClass} mt-1 block w-full`} />
                    </label>
                    <label className="text-sm text-espresso">{translate('Employee code')}
                      <input value={draft.employeeCode} onChange={e => patchDraft({ employeeCode: e.target.value })} className={`${inputClass} mt-1 block w-full`} />
                    </label>
                    <label className="text-sm text-espresso">{translate('Status')}
                      <select value={draft.status} onChange={e => patchDraft({ status: e.target.value })} className={`${inputClass} mt-1 block w-full`}>
                        <option value="active">{translate('active')}</option>
                        <option value="inactive">{translate('inactive')}</option>
                      </select>
                    </label>
                    <label className="text-sm text-espresso">{translate('New password (optional)')}
                      <input type="password" value={draft.password} onChange={e => patchDraft({ password: e.target.value })} className={`${inputClass} mt-1 block w-full`} />
                    </label>
                    <div className="flex items-end gap-3">
                      <label className="min-w-0 flex-1 text-sm text-espresso">{translate('Photo URL')}
                        <input value={draft.photoUrl} onChange={e => patchDraft({ photoUrl: e.target.value })} className={`${inputClass} mt-1 block w-full`} placeholder="/images/staff/yuki.jpg" />
                      </label>
                      <Avatar url={draft.photoUrl.trim() || null} name={draft.name || th.name} />
                    </div>
                    <PhotoPicker label={translate('Upload a photo')} onUploaded={url => patchDraft({ photoUrl: url })} />
                    <label className="text-sm text-espresso">{translate('Languages')}
                      <input value={draft.languages} onChange={e => patchDraft({ languages: e.target.value })} className={`${inputClass} mt-1 block w-full`} placeholder="Tiếng Việt, English" />
                    </label>
                    <label className="text-sm text-espresso md:col-span-2">{translate('Short bio')}
                      <textarea value={draft.bio} onChange={e => patchDraft({ bio: e.target.value })} rows={3} className={`${inputClass} mt-1 block w-full`} />
                    </label>
                    <div className="flex gap-2 md:col-span-2">
                      <button type="submit" disabled={saving} className="rounded-lg bg-bronze px-4 py-2 text-sm font-semibold text-white hover:bg-bronze-deep disabled:opacity-50">{translate('Save profile')}</button>
                      <button type="button" onClick={() => { setEditingId(null); setDraft(null); }} className="rounded-lg border border-line px-4 py-2 text-sm text-espresso">{translate('Cancel')}</button>
                    </div>
                  </form>
                )}

                <fieldset className="mt-3"><legend className="text-sm font-semibold text-espresso">{translate('Qualified courses')}</legend>
                  <div className="mt-2 flex flex-wrap gap-3">{courses.map(course => <label key={course.courseId} className="text-sm text-espresso">
                    <input type="checkbox" checked={(th.courseIds || []).includes(course.courseId)} onChange={event => setTherapists(current => current.map(item => item.therapistId === th.therapistId
                      ? { ...item, courseIds: event.target.checked ? [...(item.courseIds || []), course.courseId] : (item.courseIds || []).filter((id: number) => id !== course.courseId) } : item))} /> {course.courseName}
                  </label>)}</div>
                </fieldset>
                <div className="mt-3 flex flex-wrap gap-2">
                  <input aria-label={translate('Years of experience')} type="number" min="0" placeholder={translate('Years of experience')} value={th.experienceYears ?? ''} onChange={event => setTherapists(current => current.map(item => item.therapistId === th.therapistId ? { ...item, experienceYears: event.target.value } : item))} className={smallInput} />
                  <input aria-label={translate('Specialties')} placeholder={translate('Specialties')} value={th.specialties || ''} onChange={event => setTherapists(current => current.map(item => item.therapistId === th.therapistId ? { ...item, specialties: event.target.value } : item))} className={smallInput} />
                  <button type="button" onClick={() => void saveQualifications(th)} className="rounded bg-bronze px-3 py-1 text-sm text-white hover:bg-bronze-deep">{translate('Save qualifications')}</button>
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
