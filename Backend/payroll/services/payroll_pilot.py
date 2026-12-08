def diagnose_root_cause(field_name, patilone_val, external_val, patilone_row=None, ext_row=None):
    p_val = float(patilone_val or 0)
    e_val = float(external_val or 0)
    diff = abs(p_val - e_val)

    if diff == 0:
        return None

    if abs(diff - 100) < 0.01 and (p_val in (300, 200) or e_val in (300, 200)):
        return {
            "category": "MAHARASHTRA_PT_FEBRUARY",
            "severity": "INFO",
            "explanation": "Maharashtra Professional Tax February statutory surcharge (₹300 vs standard ₹200).",
        }

    if p_val == 1800 and e_val > 1800:
        return {
            "category": "EPF_CEILING_TREATMENT",
            "severity": "WARNING",
            "explanation": "PatilOne applied the statutory ₹15,000 cap (₹1,800) whereas external benchmark calculated uncapped EPF.",
        }

    return {
        "category": "ROUNDING_OR_POLICY_VARIANCE",
        "severity": "INFO" if diff <= 5 else "WARNING",
        "explanation": f"Variance of ₹{diff:.2f} detected on {field_name} (PatilOne: ₹{p_val:.2f}, External: ₹{e_val:.2f}).",
    }


def compare_kredily_registers(patilone_records: list, kredily_records: list):
    k_map = {str(r.get("employee_code") or r.get("emp_code") or "").strip().upper(): r for r in kredily_records}
    deltas = []
    matched_cnt = 0
    exact_cnt = 0
    variance_cnt = 0
    total_net_delta = 0.0

    for p in patilone_records:
        code = str(p.get("employee_code") or "").strip().upper()
        k = k_map.get(code)
        if not k:
            continue
        matched_cnt += 1
        p_net = float(p.get("net_pay") or 0)
        k_net = float(k.get("net_pay") or 0)
        p_epf = float(p.get("epf_employee") or 0)
        k_epf = float(k.get("epf_employee") or 0)
        p_pt = float(p.get("professional_tax") or 0)
        k_pt = float(k.get("professional_tax") or 0)

        net_delta = round(p_net - k_net, 2)
        epf_delta = round(p_epf - k_epf, 2)
        pt_delta = round(p_pt - k_pt, 2)
        total_net_delta += abs(net_delta)

        diag = None
        if pt_delta != 0:
            diag = diagnose_root_cause("professional_tax", p_pt, k_pt, p, k)
        elif epf_delta != 0:
            diag = diagnose_root_cause("employeeDeductions", p_epf, k_epf, p, k)
        elif net_delta != 0:
            diag = diagnose_root_cause("net_pay", p_net, k_net, p, k)

        is_exact = abs(net_delta) == 0 and abs(epf_delta) == 0 and abs(pt_delta) == 0
        if is_exact:
            exact_cnt += 1
        else:
            variance_cnt += 1

        deltas.append({
            "employee_code": code,
            "patilOneNet": p_net,
            "kredilyNet": k_net,
            "netDelta": net_delta,
            "epfDelta": epf_delta,
            "ptDelta": pt_delta,
            "status": "EXACT_MATCH" if is_exact else "VARIANCE",
            "diagnosis": diag,
        })

    return {
        "summary": {
            "matchedCount": matched_cnt,
            "exactMatchCount": exact_cnt,
            "varianceCount": variance_cnt,
            "totalNetDelta": round(total_net_delta, 2),
        },
        "employeeDeltas": deltas,
    }
