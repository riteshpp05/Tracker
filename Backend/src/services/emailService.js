// src/services/emailService.js
import nodemailer from "nodemailer";

let cachedTransporter = null;

export const createTransporter = () => {
  if (cachedTransporter) return cachedTransporter;
  if (!process.env.OUTLOOK_EMAIL || !process.env.OUTLOOK_PASSWORD) {
    throw new Error("Email transport not configured: OUTLOOK_EMAIL and OUTLOOK_PASSWORD are required.");
  }
  cachedTransporter = nodemailer.createTransport({
    host: process.env.SMTP_HOST || "smtp.office365.com",
    port: Number(process.env.SMTP_PORT) || 587,
    secure: false,
    pool: true,
    maxConnections: 3,
    auth: {
      user: process.env.OUTLOOK_EMAIL,
      pass: process.env.OUTLOOK_PASSWORD,
    },
    tls: {
      minVersion: "TLSv1.2",
      rejectUnauthorized: true,
    },
  });
  return cachedTransporter;
};

export const verifyConnection = async () => {
  await createTransporter().verify();
};

// { to, cc?, bcc?, subject, body, isHtml? }
export const sendSingleEmail = async ({
  to,
  cc,
  bcc,
  subject,
  body,
  isHtml = false,
}) => {
  const info = await createTransporter().sendMail({
    from: `"${process.env.SENDER_NAME || "Timesheet System"}" <${process.env.OUTLOOK_EMAIL}>`,
    to,
    cc: cc || undefined,
    bcc: bcc || undefined,
    subject,
    [isHtml ? "html" : "text"]: body,
  });
  return info.messageId;
};
