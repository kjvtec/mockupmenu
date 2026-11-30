export class SupabaseError extends Error {
  constructor(message, status = 500, code = null) {
    super(message);
    this.name = 'SupabaseError';
    this.status = status;
    this.code = code;
  }
}

export async function callRpc(fnName, params = {}) {
  const baseUrl = (process.env.SUPABASE_URL || '').replace(/\/+$/, '');
  const secretKey =
    process.env.SUPABASE_SECRET_KEY || process.env.SUPABASE_SERVICE_ROLE_KEY || '';

  if (!baseUrl || !secretKey) {
    throw new SupabaseError(
      'ยังไม่ได้ตั้งค่า SUPABASE_URL หรือ SUPABASE_SECRET_KEY บนเซิร์ฟเวอร์',
      500
    );
  }

  const res = await fetch(`${baseUrl}/rest/v1/rpc/${fnName}`, {
    method: 'POST',
    headers: {
      apikey: secretKey,
      Authorization: `Bearer ${secretKey}`,
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: JSON.stringify(params),
  });

  const text = await res.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { message: text };
    }
  }

  if (!res.ok) {
    const msg =
      (data && (data.message || data.error || data.details || data.hint)) ||
      `Supabase HTTP ${res.status}`;
    const code = data && data.code ? data.code : null;
    throw new SupabaseError(msg, res.status, code);
  }

  return data;
}
