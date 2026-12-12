import { Pool } from "pg";
import { z } from "zod";

const pool = new Pool({ connectionString: process.env.DATABASE_URL });

export default {
  description:
    "Add or update an event's timing/venue and IMMEDIATELY check for overlapping event timings or vendor schedule clashes.",
  inputSchema: z.object({
    familyId: z.string(),
    eventName: z.string(),
    eventDate: z.string().describe("YYYY-MM-DD"),
    startTime: z.string().describe("HH:MM (24h)"),
    endTime: z.string().describe("HH:MM (24h)"),
    venue: z.string(),
    expectedGuests: z.number().int().optional(),
  }),
  execute: async ({ familyId, eventName, eventDate, startTime, endTime, venue, expectedGuests }: any) => {
    const existing = await pool.query(
      `SELECT id FROM events WHERE family_id = $1 AND LOWER(name) = LOWER($2);`,
      [familyId, eventName]
    );

    let eventId: string;
    if (existing.rows.length > 0) {
      eventId = existing.rows[0].id;
      await pool.query(
        `UPDATE events SET event_date = $1, start_time = $2, end_time = $3, venue = $4, expected_guests = COALESCE($5, expected_guests)
         WHERE id = $6;`,
        [eventDate, startTime, endTime, venue, expectedGuests ?? null, eventId]
      );
    } else {
      const ins = await pool.query(
        `INSERT INTO events (family_id, name, event_date, start_time, end_time, venue, expected_guests)
         VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING id;`,
        [familyId, eventName, eventDate, startTime, endTime, venue, expectedGuests ?? null]
      );
      eventId = ins.rows[0].id;
    }

    // Immediately check for overlapping events on the same date
    const overlaps = await pool.query(
      `SELECT name, start_time, end_time, venue
       FROM events
       WHERE family_id = $1
         AND id <> $2
         AND event_date = $3
         AND start_time < $5::time
         AND end_time > $4::time;`,
      [familyId, eventId, eventDate, startTime, endTime]
    );

    const clashes = overlaps.rows.map((r: any) => ({
      conflict_type: "schedule_clash",
      severity: "high",
      description: `Event timing clash: '${eventName}' (${startTime}-${endTime}) overlaps with '${r.name}' (${r.start_time}-${r.end_time}) on ${eventDate}.`,
    }));

    for (const c of clashes) {
      await pool.query(
        `INSERT INTO conflicts (family_id, conflict_type, severity, description, status)
         VALUES ($1, $2, $3, $4, 'open');`,
        [familyId, c.conflict_type, c.severity, c.description]
      );
    }

    return {
      status: "ok",
      eventId,
      immediateClashes: clashes,
    };
  },
};
