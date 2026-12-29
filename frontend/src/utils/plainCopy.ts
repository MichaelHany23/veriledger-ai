import type { Discrepancy, Lang } from "../types";

export function friendlyFieldName(fieldName: string | null | undefined, lang: Lang): string | null {
  if (!fieldName) return null;
  const en: Record<string, string> = {
    supplier_name: "Supplier",
    supplier_tax_id: "Tax ID",
    invoice_number: "Invoice number",
    invoice_date: "Invoice date",
    due_date: "Due date",
    po_number: "Purchase order",
    iban: "Bank account (IBAN)",
    currency: "Currency",
    net: "Subtotal",
    vat_amount: "VAT",
    total: "Total",
  };
  const ar: Record<string, string> = {
    supplier_name: "اسم المورد",
    supplier_tax_id: "الرقم الضريبي",
    invoice_number: "رقم الفاتورة",
    invoice_date: "تاريخ الفاتورة",
    due_date: "تاريخ الاستحقاق",
    po_number: "رقم أمر الشراء",
    iban: "رقم الآيبان",
    currency: "العملة",
    net: "الصافي",
    vat_amount: "الضريبة",
    total: "الإجمالي",
  };
  return (lang === "ar" ? ar : en)[fieldName] || null;
}

export interface DiscrepancyGuidance {
  whatWrong: string;
  whatToDo: string;
}

export function explainDiscrepancyWithAction(d: Discrepancy, lang: Lang): DiscrepancyGuidance {
  const fieldLabel = friendlyFieldName(d.field_name, lang);

  if (d.code === "READER_DISAGREE") {
    return lang === "ar"
      ? {
          whatWrong: fieldLabel
            ? `اختلف القارئان في قراءة «${fieldLabel}».`
            : "اختلف القارئان في قراءة أحد الحقول.",
          whatToDo: "قارن القيمة مع الفاتورة الأصلية بجانبك قبل الاعتماد أو الرفض.",
        }
      : {
          whatWrong: fieldLabel
            ? `The two readers disagreed on ${fieldLabel}.`
            : "The two readers disagreed on one or more values.",
          whatToDo: "Check the value directly on the PDF before approving or rejecting.",
        };
  }

  if (d.code === "FIELD_MISSING") {
    return lang === "ar"
      ? {
          whatWrong: fieldLabel
            ? `حقل «${fieldLabel}» غير موجود أو غير واضح على الفاتورة.`
            : "أحد الحقول الأساسية ناقص أو غير مقروء.",
          whatToDo: "راجع الفاتورة الأصلية؛ وإذا كانت البيانات ناقصة فاطلب نسخة أوضح من المورد.",
        }
      : {
          whatWrong: fieldLabel
            ? `${fieldLabel} is missing or unreadable on the invoice.`
            : "A required invoice field is missing or unreadable.",
          whatToDo: "Check the PDF; if it is missing or blurred, reject and ask the supplier for a clear copy.",
        };
  }

  const enMap: Record<string, DiscrepancyGuidance> = {
    BANK_CHANGED: {
      whatWrong: "The bank account (IBAN) on this invoice does not match the supplier record.",
      whatToDo: "Verify the bank change directly with the supplier by phone before paying.",
    },
    VENDOR: {
      whatWrong: "This supplier is not in the approved vendor directory.",
      whatToDo: "Confirm the supplier's tax ID and have an admin approve them in Suppliers first.",
    },
    VENDOR_UNKNOWN: {
      whatWrong: "This supplier is not in the approved vendor directory.",
      whatToDo: "Confirm the supplier's tax ID and have an admin approve them in Suppliers first.",
    },
    VENDOR_BLOCKED: {
      whatWrong: "This supplier account is blocked or still pending approval.",
      whatToDo: "Do not pay until an admin reviews and activates this supplier.",
    },
    MATH: {
      whatWrong: "The subtotal, VAT, and total on the invoice do not add up.",
      whatToDo: "Reject the invoice and ask the supplier to issue a corrected copy.",
    },
    MATH_ERROR: {
      whatWrong: "The subtotal, VAT, and total on the invoice do not add up.",
      whatToDo: "Reject the invoice and ask the supplier to issue a corrected copy.",
    },
    VAT_RATE: {
      whatWrong: "The VAT amount does not match the country tax rate for these items.",
      whatToDo: "Check whether any line items are exempt, or reject for a corrected tax invoice.",
    },
    VAT_MISMATCH: {
      whatWrong: "The VAT amount does not match the country tax rate for these items.",
      whatToDo: "Check whether any line items are exempt, or reject for a corrected tax invoice.",
    },
    CAP: {
      whatWrong: "The invoice total is above the automatic approval limit.",
      whatToDo: "Review the PDF and order details, then approve with a short written note if everything matches.",
    },
    CAP_EXCEEDED: {
      whatWrong: "The invoice total is above the automatic approval limit.",
      whatToDo: "Review the PDF and order details, then approve with a short written note if everything matches.",
    },
    PRICE_OVER: {
      whatWrong: "A line unit price is higher than the price agreed on the purchase order.",
      whatToDo: "Check if a price change was approved; otherwise reject and request a credit note or revised invoice.",
    },
    QTY_OVER: {
      whatWrong: "The billed quantity is higher than what was ordered or received.",
      whatToDo: "Confirm with receiving whether more goods arrived, or reject for the correct quantity.",
    },
    GRN_MISSING: {
      whatWrong: "No goods receipt has been recorded for this purchase order yet.",
      whatToDo: "Wait for the warehouse team to log receipt before approving payment.",
    },
    PO_MISSING: {
      whatWrong: "No matching purchase order was found.",
      whatToDo: "Check the purchase order number on the PDF or confirm with procurement.",
    },
    PO_EXPIRED: {
      whatWrong: "The referenced purchase order has passed its expiry date.",
      whatToDo: "Confirm with procurement whether late delivery was authorized before approving.",
    },
    DUP_FILE: {
      whatWrong: "This exact PDF file was already uploaded earlier.",
      whatToDo: "No action needed — the earlier copy is already on record.",
    },
    DUP_NUMBER: {
      whatWrong: "This invoice number was already used for this supplier.",
      whatToDo: "Check the earlier invoice. If it was rejected and corrected, an admin can release the number.",
    },
    DUP_NEAR: {
      whatWrong: "This invoice closely resembles another recent invoice from the same supplier.",
      whatToDo: "Compare dates and amounts to make sure this is not a double bill.",
    },
    SPLIT_INVOICE: {
      whatWrong: "Combined invoices against this order exceed the received quantity.",
      whatToDo: "Check earlier invoices on this purchase order before approving any further billing.",
    },
  };

  const arMap: Record<string, DiscrepancyGuidance> = {
    BANK_CHANGED: {
      whatWrong: "رقم الآيبان المذكور في الفاتورة لا يطابق المسجّل للمورد.",
      whatToDo: "تأكد من تغيير الحساب البنكي بالاتصال المباشر بالمورد قبل الدفع.",
    },
    VENDOR: {
      whatWrong: "هذا المورد غير مسجّل في دليل الموردين المعتمدين.",
      whatToDo: "تحقق من الرقم الضريبي واطلب من المدير اعتماد المورد أولاً.",
    },
    VENDOR_UNKNOWN: {
      whatWrong: "هذا المورد غير مسجّل في دليل الموردين المعتمدين.",
      whatToDo: "تحقق من الرقم الضريبي واطلب من المدير اعتماد المورد أولاً.",
    },
    VENDOR_BLOCKED: {
      whatWrong: "حساب هذا المورد موقوف أو بانتظار التفعيل.",
      whatToDo: "لا تعتمد الدفع قبل مراجعة المدير لحالة المورد.",
    },
    MATH: {
      whatWrong: "الصافي والضريبة والإجمالي لا يتطابقون حسابياً.",
      whatToDo: "ارفض الفاتورة واطلب من المورد نسخة مصححة.",
    },
    MATH_ERROR: {
      whatWrong: "الصافي والضريبة والإجمالي لا يتطابقون حسابياً.",
      whatToDo: "ارفض الفاتورة واطلب من المورد نسخة مصححة.",
    },
    VAT_RATE: {
      whatWrong: "قيمة الضريبة لا تطابق النسبة المقررة لهذه البنود.",
      whatToDo: "تحقق مما إذا كانت بعض البنود معفاة، أو ارفض الفاتورة لتصحيح الضريبة.",
    },
    VAT_MISMATCH: {
      whatWrong: "قيمة الضريبة لا تطابق النسبة المقررة لهذه البنود.",
      whatToDo: "تحقق مما إذا كانت بعض البنود معفاة، أو ارفض الفاتورة لتصحيح الضريبة.",
    },
    CAP: {
      whatWrong: "إجمالي الفاتورة يتجاوز حد الترحيل التلقائي.",
      whatToDo: "راجع الفاتورة وأمر الشراء، ثم اعتمدها مع ذكر السبب إذا كان كل شيء سليماً.",
    },
    CAP_EXCEEDED: {
      whatWrong: "إجمالي الفاتورة يتجاوز حد الترحيل التلقائي.",
      whatToDo: "راجع الفاتورة وأمر الشراء، ثم اعتمدها مع ذكر السبب إذا كان كل شيء سليماً.",
    },
    PRICE_OVER: {
      whatWrong: "سعر أحد البنود أعلى من السعر المتفق عليه في أمر الشراء.",
      whatToDo: "تأكد من وجود موافقة على السعر الجديد، وإلا ارفض الفاتورة لطلب تعديلها.",
    },
    QTY_OVER: {
      whatWrong: "الكمية المفوترة أكبر من الكمية المطلوبة أو المستلمة.",
      whatToDo: "راجع فريق الاستلام للتأكد من الكمية الفعلية أو ارفض الفاتورة لتعديلها.",
    },
    GRN_MISSING: {
      whatWrong: "لا يوجد سند استلام مسجّل لأمر الشراء هذا حتى الآن.",
      whatToDo: "انتظر تسجيل الاستلام في المخزن قبل اعتماد الصرف.",
    },
    PO_MISSING: {
      whatWrong: "لم نعثر على أمر شراء مطابق لهذه الفاتورة.",
      whatToDo: "تأكد من رقم أمر الشراء على الفاتورة أو راجع فريق المشتريات.",
    },
    PO_EXPIRED: {
      whatWrong: "انتهت صلاحية أمر الشراء المذكور في الفاتورة.",
      whatToDo: "تأكد مع المشتريات من قبول التوريد المتأخر قبل الاعتماد.",
    },
    DUP_FILE: {
      whatWrong: "تم رفع ملف PDF هذا بعينه من قبل.",
      whatToDo: "لا حاجة لأي إجراء — النسخة السابقة مسجلة بالفعل.",
    },
    DUP_NUMBER: {
      whatWrong: "رقم الفاتورة هذا مسجّل مسبقاً لنفس المورد.",
      whatToDo: "راجع الفاتورة السابقة، وإذا كانت مرفوضة ومصححة يمكن للمدير تحرير الرقم.",
    },
    DUP_NEAR: {
      whatWrong: "هذه الفاتورة تشبه فاتورة أخرى حديثة لنفس المورد.",
      whatToDo: "قارن التواريخ والمبالغ للتأكد من عدم تكرار الصرف.",
    },
    SPLIT_INVOICE: {
      whatWrong: "مجموع الفواتير على أمر الشراء يتجاوز الكمية المستلمة.",
      whatToDo: "راجع الفواتير السابقة على نفس الأمر قبل اعتماد أي فاتورة إضافية.",
    },
  };

  const found = (lang === "ar" ? arMap : enMap)[d.code];
  if (found) return found;

  return {
    whatWrong: d.message,
    whatToDo:
      lang === "ar"
        ? "راجع الفاتورة الأصلية بجانبك ثم قرّر الاعتماد أو الرفض."
        : "Check the PDF alongside the extracted details, then approve or reject.",
  };
}

export function friendlyEventLabel(action: string, lang: Lang): string {
  const en: Record<string, string> = {
    DOCUMENT_INGESTED: "Invoice checked",
    INVOICE_POSTED: "Posted to ledger",
    DUPLICATE_FILE_REJECTED: "Duplicate file stopped",
    DUPLICATE_NUMBER_REJECTED: "Duplicate number stopped",
    EXCEPTION_APPROVED: "Approved and posted",
    EXCEPTION_REJECTED: "Invoice rejected",
    INVOICE_NUMBER_RELEASED: "Invoice number released",
    JOURNAL_REVERSED: "Ledger entry reversed",
    VENDOR_UPDATED: "Supplier updated",
    N8N_RESUME_URL_REGISTERED: "Review notification sent",
    N8N_WORKFLOW_RESUMED: "Workflow updated",
    N8N_WORKFLOW_FAILED: "Workflow error logged",
  };
  const ar: Record<string, string> = {
    DOCUMENT_INGESTED: "فحص فاتورة",
    INVOICE_POSTED: "ترحيل للدفتر",
    DUPLICATE_FILE_REJECTED: "إيقاف ملف مكرر",
    DUPLICATE_NUMBER_REJECTED: "إيقاف رقم مكرر",
    EXCEPTION_APPROVED: "اعتماد وترحيل",
    EXCEPTION_REJECTED: "رفض فاتورة",
    INVOICE_NUMBER_RELEASED: "تحرير رقم فاتورة",
    JOURNAL_REVERSED: "عكس قيد محاسبي",
    VENDOR_UPDATED: "تحديث بيانات مورد",
    N8N_RESUME_URL_REGISTERED: "إرسال تنبيه مراجعة",
    N8N_WORKFLOW_RESUMED: "تحديث سير العمل",
    N8N_WORKFLOW_FAILED: "تسجيل خطأ في سير العمل",
  };
  return (lang === "ar" ? ar : en)[action] || action.replace(/_/g, " ").toLowerCase();
}

export function friendlyRejectReason(code: string, lang: Lang): string {
  const en: Record<string, string> = {
    BANK_MISMATCH: "Bank account mismatch",
    PRICE_OVERCHARGE: "Price higher than purchase order",
    QTY_DISCREPANCY: "Quantity does not match receipt",
    INVALID_VENDOR: "Unapproved or unknown supplier",
    MATH_OR_TAX_ERROR: "Subtotal or VAT calculation error",
    SUSPECTED_FRAUD: "Suspected fraudulent invoice",
    MISSING_GRN: "Goods not received yet",
    OTHER: "Other reason",
  };
  const ar: Record<string, string> = {
    BANK_MISMATCH: "اختلاف الحساب البنكي (الآيبان)",
    PRICE_OVERCHARGE: "السعر أعلى من أمر الشراء",
    QTY_DISCREPANCY: "الكمية لا تطابق الاستلام",
    INVALID_VENDOR: "مورد غير معتمد أو غير مسجل",
    MATH_OR_TAX_ERROR: "خطأ في الحساب أو الضريبة",
    SUSPECTED_FRAUD: "اشتباه في فاتورة غير سليمة",
    MISSING_GRN: "لم يتم استلام البضاعة بعد",
    OTHER: "سبب آخر",
  };
  return (lang === "ar" ? ar : en)[code] || code;
}

export function formatDateShort(iso: string | null | undefined, lang: Lang): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-EG" : "en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(dt);
}

export function formatDateTimeShort(iso: string, lang: Lang): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-EG" : "en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(dt);
}
