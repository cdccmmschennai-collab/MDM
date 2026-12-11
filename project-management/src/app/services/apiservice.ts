import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';

@Injectable({
  providedIn: 'root',
})
export class ApiService {

  private baseUrl = environment.apiUrl

  constructor(private http: HttpClient) { }

  // Generic GET all
  getAll<T>(endpoint: string): Observable<T[]> {
    return this.http.get<T[]>(`${this.baseUrl}${endpoint}/`);
  }

  getAllWithPage<T>(endpoint: string, page: number = 1, pageSize: number = 50,search=''): Observable<any> {
  let params = new HttpParams()
    .set('page', page)
    .set('page_size', pageSize);

   if (search) {
    params = params.set('search', search);
  }


  return this.http.get<any>(`${this.baseUrl}${endpoint}/`, { params });
}

  // Generic GET by ID
  getById<T>(endpoint: string, id: number | string): Observable<T> {
    return this.http.get<T>(`${this.baseUrl}${endpoint}/${id}/`);
  }

  // Generic CREATE
  create<T>(endpoint: string, data: T): Observable<T> {
    return this.http.post<T>(`${this.baseUrl}${endpoint}/`, data);
  }

  // Generic UPDATE
  update<T>(endpoint: string, id: number | string, data: T): Observable<T> {
    return this.http.put<T>(`${this.baseUrl}${endpoint}/${id}/`, data);
  }

  // Generic DELETE
  delete(endpoint: string, id: number | string): Observable<any> {
    return this.http.delete(`${this.baseUrl}${endpoint}/${id}/`);
  }

  
  uploadExcel(file: File, id: number | string) {
    const formData = new FormData();
    formData.append("file", file);
    return this.http.post(`${this.baseUrl}uploadtemplate`, formData);
  }

   find<T>(endpoint: string, params: HttpParams): Observable<T[]> {
    return this.http.get<T[]>(`${this.baseUrl}${endpoint}/`, { params });
  }

   findSingle<T>(endpoint: string, params: HttpParams): Observable<T> {
    return this.http.get<T>(`${this.baseUrl}${endpoint}/`, { params });
  }


   deleteAll(endpoint: string): Observable<any> {
    return this.http.delete(`${this.baseUrl}${endpoint}/`);
  }

   getDropdown(endpoint: string, level: string, filters: {
      noun?: number;
      modifier1?: number;
      modifier2?: number;
      modifier3?: number;
      template_id?: number;
      attribute_id?: number;
      data_mode?: string;
      source?: number;      // 1 = also list source-only items (ItemSource without ClassificationValue)
    },targetTable=false
  ): Observable<any[]> {

    let params = new HttpParams().set('level', level);

    Object.keys(filters).forEach(key => {
      const value = (filters as any)[key];
      if (value !== null && value !== undefined) {
        params = params.set(key, value.toString());
      }
    });
    if(targetTable)
      params=params.set('page','im')

    return this.http.get<any[]>(`${this.baseUrl}${endpoint}/`, { params });
  }

    // Generic UPDATE
  updateItemMaster<T>(endpoint: string, id: number | string, data: T): Observable<T> {
    return this.http.put<T>(`${this.baseUrl}${endpoint}/`, data);
  }

  search(payload: any,page: number = 1, pageSize: number = 50): Observable<any> {
    let params = new HttpParams()
      .set('page', page)
      .set('page_size', pageSize);
  return this.http.post(`${this.baseUrl}search/`, payload, { params });
}

// Multipart upload (FormData), e.g. item-master-attachments
uploadForm<T>(endpoint: string, formData: FormData): Observable<T> {
  return this.http.post<T>(`${this.baseUrl}${endpoint}/`, formData);
}

// GET a file as a Blob (authenticated download), e.g. item-master-attachments/5/download
downloadBlob(endpoint: string): Observable<Blob> {
  return this.http.get(`${this.baseUrl}${endpoint}/`, { responseType: 'blob' });
}

// Excel export of all Item Master advanced-search results (same payload as search())
downloadItemSearchExcel(payload: any): Observable<Blob> {
  return this.http.post(`${this.baseUrl}search/item-export/`, payload, { responseType: 'blob' });
}

// Excel export of all Manufacturer Reference advanced-search results (same payload as search())
downloadManufacturerSearchExcel(payload: any): Observable<Blob> {
  return this.http.post(`${this.baseUrl}search/manufacturer-export/`, payload, { responseType: 'blob' });
}

// Long Text Search screen (payload: { filters, data_mode })
longTextSearch(payload: any, page: number = 1, pageSize: number = 50): Observable<any> {
  const params = new HttpParams().set('page', page).set('page_size', pageSize);
  return this.http.post(`${this.baseUrl}long-text-search/`, payload, { params });
}

// Excel export of all Long Text Search results (same payload as longTextSearch())
downloadLongTextSearchExcel(payload: any): Observable<Blob> {
  return this.http.post(`${this.baseUrl}long-text-search/export/`, payload, { responseType: 'blob' });
}

// Report screen: Discipline-wise incomplete mandatory fields + paginated item details
getReport(page: number = 1, pageSize: number = 10, refresh = false): Observable<any> {
  let params = new HttpParams().set('page', page).set('page_size', pageSize);
  if (refresh) params = params.set('refresh', '1');
  return this.http.get(`${this.baseUrl}report/`, { params });
}

// Excel export of the whole Report (Summary + Details sheets)
downloadReportExcel(): Observable<Blob> {
  return this.http.get(`${this.baseUrl}report/export/`, { responseType: 'blob' });
}

// Report screen, Class Attribute Completion: all matrix attributes per classification
getClassCompletion(page: number = 1, pageSize: number = 10, refresh = false): Observable<any> {
  let params = new HttpParams().set('page', page).set('page_size', pageSize);
  if (refresh) params = params.set('refresh', '1');
  return this.http.get(`${this.baseUrl}report/class-completion/`, { params });
}

// Excel export of Class Attribute Completion (Classification + Items sheets)
downloadClassCompletionExcel(): Observable<Blob> {
  return this.http.get(`${this.baseUrl}report/class-completion/export/`, { responseType: 'blob' });
}

// Report screen, Placeholder Detection (paginated)
getPlaceholderReport(page: number = 1, pageSize: number = 10, refresh = false): Observable<any> {
  let params = new HttpParams().set('page', page).set('page_size', pageSize);
  if (refresh) params = params.set('refresh', '1');
  return this.http.get(`${this.baseUrl}report/placeholder/`, { params });
}

// Excel export of Placeholder Detection (Summary + Details sheets)
downloadPlaceholderExcel(): Observable<Blob> {
  return this.http.get(`${this.baseUrl}report/placeholder/export/`, { responseType: 'blob' });
}

// Report screen, Source Gap Report (paginated)
getSourceGapReport(page: number = 1, pageSize: number = 10, refresh = false): Observable<any> {
  let params = new HttpParams().set('page', page).set('page_size', pageSize);
  if (refresh) params = params.set('refresh', '1');
  return this.http.get(`${this.baseUrl}report/source-gap/`, { params });
}

// Excel export of the Source Gap Report (Summary + Details sheets)
downloadSourceGapExcel(): Observable<Blob> {
  return this.http.get(`${this.baseUrl}report/source-gap/export/`, { responseType: 'blob' });
}

// Report screen, Exact Duplicate (paginated)
getExactDuplicateReport(page: number = 1, pageSize: number = 10, refresh = false): Observable<any> {
  let params = new HttpParams().set('page', page).set('page_size', pageSize);
  if (refresh) params = params.set('refresh', '1');
  return this.http.get(`${this.baseUrl}report/exact-duplicate/`, { params });
}

// Excel export of the Exact Duplicate report (Summary + Details sheets)
downloadExactDuplicateExcel(): Observable<Blob> {
  return this.http.get(`${this.baseUrl}report/exact-duplicate/export/`, { responseType: 'blob' });
}

// Attribute Duplicate: material codes with exactly the same attribute values
getAttributeDuplicateReport(page: number = 1, pageSize: number = 10, refresh = false): Observable<any> {
  let params = new HttpParams().set('page', page).set('page_size', pageSize);
  if (refresh) params = params.set('refresh', '1');
  return this.http.get(`${this.baseUrl}report/attribute-duplicate/`, { params });
}

// Excel export of the Attribute Duplicate report (Summary + Details sheets)
downloadAttributeDuplicateExcel(): Observable<Blob> {
  return this.http.get(`${this.baseUrl}report/attribute-duplicate/export/`, { responseType: 'blob' });
}

// Value Edition: attributes / materials enriched by users vs the client's original data
getValueAdditionReport(section: 'materials' | 'attributes', discipline: string | null, page: number = 1,
                       pageSize: number = 10, refresh = false): Observable<any> {
  let params = new HttpParams().set('section', section).set('page', page).set('page_size', pageSize);
  if (discipline !== null) params = params.set('discipline', discipline);
  if (refresh) params = params.set('refresh', '1');
  return this.http.get(`${this.baseUrl}report/value-addition/`, { params });
}

// Excel export of the Value Edition report (Summary + Material-wise + Attribute-wise sheets)
downloadValueAdditionExcel(discipline: string | null): Observable<Blob> {
  let params = new HttpParams();
  if (discipline !== null) params = params.set('discipline', discipline);
  return this.http.get(`${this.baseUrl}report/value-addition/export/`, { params, responseType: 'blob' });
}

itemAdvancedSearch(payload: any, page: number = 1, pageSize: number = 50): Observable<any> {
    let params = new HttpParams()
      .set('page', page)
      .set('page_size', pageSize);
  return this.http.post(`${this.baseUrl}item-advanced-search/`, payload, { params });
}

// Excel export of all Item Master Advanced Search results (same payload as itemAdvancedSearch())
downloadItemAdvancedSearchExcel(payload: any): Observable<Blob> {
  return this.http.post(`${this.baseUrl}item-advanced-search/export/`, payload, { responseType: 'blob' });
}


}
