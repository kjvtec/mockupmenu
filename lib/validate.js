export class BadDataError extends Error {
  constructor(message) {
    super(message);
    this.name = 'BadDataError';
  }
}

// Mirror of server.py SCHEMA: "i" = integer, "t" = text
export const SCHEMA = {
  permissiongroup: {
    permissiongroupid: 'i',
    permissioncategoryid: 'i',
    permissiongrouptype: 'i',
    permissiongrouporder: 'i',
    permissiongroupicon: 't',
    permissiongroupparam: 't',
    permissiongrouptranslate: 't',
    permissiongroupcontroller: 't',
    deleted: 'i',
    hideselectmenu: 'i',
  },
  permissiongroupname: {
    permissiongroupnameid: 'i',
    permissiongroupid: 'i',
    permissiongroupname: 't',
    langid: 'i',
  },
  permissionitem: {
    permissionitemid: 'i',
    permissiongroupid: 'i',
    permissionitemparam: 't',
    permissionitemtranslate: 't',
    permissionitemcontroller: 't',
    permissionitemurl: 't',
    permissionitemorder: 'i',
    permissionitemidparent: 'i',
    permissionitemassign: 'i',
    permissionshoptype: 't',
    permissionfeature: 'i',
    remark: 't',
    systemedition: 'i',
    programtypeid: 'i',
    deleted: 'i',
    permissionitemicon: 't',
  },
  permissionitemname: {
    permissionitemnameid: 'i',
    permissionitemid: 'i',
    permissionitemname: 't',
    langid: 'i',
  },
};

export const BLUECARD = {
  enabled: [1, 0],
  url: ['https://lmsapi.private.orcloudapp.pttor.com', null],
  timeout_default: [15, 1],
  timeout_insert_transpos: [15, 1],
  timeout_3: [15, 1],
  timeout_4: [15, 1],
  earn_retry: [2, 0],
  settlement_retry: [2, 0],
  settlement_lookback_days: [60, 0],
  store_forward_interval: [1200, 1],
};

const MAX_SETTING = 999999;
const INT32_MIN = -2147483648;
const INT32_MAX = 2147483647;

function isPlainObject(v) {
  return v !== null && typeof v === 'object' && !Array.isArray(v);
}

function sameKeys(obj, spec) {
  const keys = Object.keys(obj);
  const expected = Object.keys(spec);
  if (keys.length !== expected.length) return false;
  for (const k of expected) {
    if (!Object.prototype.hasOwnProperty.call(obj, k)) return false;
  }
  return true;
}

export function checkTables(tables) {
  if (!isPlainObject(tables) || !sameKeys(tables, SCHEMA)) {
    throw new BadDataError('ต้องมีข้อมูลครบ 4 ตาราง');
  }
  for (const [name, cols] of Object.entries(SCHEMA)) {
    const rows = tables[name];
    if (!Array.isArray(rows)) {
      throw new BadDataError(`${name}: ต้องเป็น array`);
    }
    for (let i = 0; i < rows.length; i++) {
      const row = rows[i];
      if (!isPlainObject(row) || !sameKeys(row, cols)) {
        throw new BadDataError(`${name} แถว ${i + 1}: ชื่อคอลัมน์ไม่ตรงกับโครงสร้าง`);
      }
      for (const [col, kind] of Object.entries(cols)) {
        const value = row[col];
        if (value === null) continue;
        if (kind === 'i') {
          if (
            typeof value !== 'number' ||
            !Number.isInteger(value) ||
            value < INT32_MIN ||
            value > INT32_MAX
          ) {
            throw new BadDataError(
              `${name} แถว ${i + 1} คอลัมน์ ${col}: ชนิดข้อมูลไม่ถูกต้อง (${JSON.stringify(value)})`
            );
          }
        } else if (typeof value !== 'string') {
          throw new BadDataError(
            `${name} แถว ${i + 1} คอลัมน์ ${col}: ชนิดข้อมูลไม่ถูกต้อง (${JSON.stringify(value)})`
          );
        }
      }
    }
  }
}

export function checkBluecard(settings) {
  if (!isPlainObject(settings) || !sameKeys(settings, BLUECARD)) {
    throw new BadDataError('ข้อมูลตั้งค่า Blue Card ไม่ครบหรือมีฟิลด์เกิน');
  }
  for (const [key, [defaultVal, minimum]] of Object.entries(BLUECARD)) {
    const value = settings[key];
    if (typeof defaultVal === 'string') {
      if (typeof value !== 'string') {
        throw new BadDataError(`${key}: ชนิดข้อมูลไม่ถูกต้อง`);
      }
    } else {
      if (typeof value !== 'number' || !Number.isInteger(value)) {
        throw new BadDataError(`${key}: ชนิดข้อมูลไม่ถูกต้อง`);
      }
      const max = key === 'enabled' ? 1 : MAX_SETTING;
      if (minimum !== null && (value < minimum || value > max)) {
        throw new BadDataError(`${key}: ค่าอยู่นอกช่วงที่รับได้`);
      }
    }
  }
  const url = settings.url;
  if (url.length > 500 || (url && !/^https?:\/\/[^\s]+$/.test(url))) {
    throw new BadDataError('url: ต้องขึ้นต้นด้วย http:// หรือ https:// และไม่มีช่องว่าง');
  }
  if (settings.enabled && !url) {
    throw new BadDataError('url: ต้องระบุเมื่ออนุญาตให้ใช้ Blue Card');
  }
}
