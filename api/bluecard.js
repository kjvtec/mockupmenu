import { callRpc } from '../lib/supabase.js';
import { BadDataError, checkBluecard } from '../lib/validate.js';

function sendJson(res, status, body) {
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  return res.status(status).send(JSON.stringify(body));
}

export default async function handler(req, res) {
  if (req.method === 'GET') {
    try {
      const data = await callRpc('menu_load_bluecard');
      return sendJson(res, 200, data);
    } catch (err) {
      return sendJson(res, 500, { error: err.message || 'โหลดข้อมูล Blue Card ไม่สำเร็จ' });
    }
  }

  if (req.method === 'PUT') {
    const contentType = (req.headers['content-type'] || '').split(';')[0].trim().toLowerCase();
    if (contentType !== 'application/json') {
      return sendJson(res, 415, { error: 'ต้องส่งเป็น application/json' });
    }

    try {
      const body = typeof req.body === 'string' ? JSON.parse(req.body) : req.body;
      if (!body || typeof body !== 'object' || Array.isArray(body)) {
        throw new BadDataError('รูปแบบข้อมูลไม่ถูกต้อง');
      }

      const { version, settings } = body;
      if (typeof version !== 'number' || !Number.isInteger(version)) {
        throw new BadDataError('version ไม่ถูกต้อง');
      }

      checkBluecard(settings);

      const result = await callRpc('menu_save_bluecard', {
        p_version: version,
        p_settings: settings,
      });

      if (!result || !result.saved) {
        return sendJson(res, 409, {
          error: 'conflict',
          version: result ? result.version : null,
        });
      }

      return sendJson(res, 200, {
        version: result.version,
        saved_at: result.saved_at,
      });
    } catch (err) {
      if (err instanceof BadDataError || err instanceof SyntaxError) {
        return sendJson(res, 400, { error: err.message });
      }
      return sendJson(res, 500, { error: err.message || 'บันทึกการตั้งค่า Blue Card ไม่สำเร็จ' });
    }
  }

  res.setHeader('Allow', 'GET, PUT');
  return sendJson(res, 405, { error: 'method not allowed' });
}
