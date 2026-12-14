// src/services/exportService.js
import ExcelJS from 'exceljs';
import pool from '../config/database.js';

function sanitizeExcelValue(val) {
  if (typeof val === "string" && /^[=+\-@\t\r]/.test(val)) {
    return `'${val}`;
  }
  return val;
}

export const createExcelExport = async (viewName, sheetName, fileNamePrefix) => {
  if (!/^[a-z_][a-z0-9_.]*$/i.test(String(viewName || ""))) {
    throw new Error("Invalid export view identifier");
  }

  const workbook = new ExcelJS.Workbook();
  workbook.creator = 'TimeTrakPro';

  const fileName = `${fileNamePrefix}_${new Date().toISOString().slice(0,10)}.xlsx`;

  // Get data from view
  const { rows } = await pool.query(`SELECT * FROM ${viewName} ORDER BY 1`);
  
  if (rows.length === 0) {
    const ws = workbook.addWorksheet(sheetName);
    ws.addRow(['No data available']);
    return { buffer: await workbook.xlsx.writeBuffer(), fileName };
  }

  const ws = workbook.addWorksheet(sheetName);
  
  // Auto-generate columns from first row
  const columns = Object.keys(rows[0]).map(key => ({
    header: key.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase()),
    key,
    width: 20
  }));
  
  ws.columns = columns;
  
  // Style headers
  ws.getRow(1).font = { bold: true };
  ws.getRow(1).fill = { 
    type: 'pattern', 
    pattern: 'solid', 
    fgColor: { argb: 'FF366092' } 
  };
  
  // Add sanitized data (prevents Excel formula injection)
  rows.forEach((row) => {
    const cleanRow = {};
    for (const [k, v] of Object.entries(row)) {
      cleanRow[k] = sanitizeExcelValue(v);
    }
    ws.addRow(cleanRow);
  });
  
  // Freeze header
  ws.views = [{ state: 'frozen', ySplit: 1 }];
  
  return { buffer: await workbook.xlsx.writeBuffer(), fileName };
};
