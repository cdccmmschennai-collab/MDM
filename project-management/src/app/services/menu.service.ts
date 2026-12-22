import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import {environment } from '../../environments/environment'
import { SafeHtml } from '@angular/platform-browser';

export interface Permission {
  view: boolean;
  create: boolean;
  edit: boolean;
  delete: boolean;
  export: boolean;
}

export interface MenuItem {
  name: string;
  url: string;
  permissions: Permission;  
  iconSvg?: SafeHtml;
}


@Injectable({
  providedIn: 'root',
})
export class MenuService {

  
  private apiUrl = environment.apiUrl+'user-menu/';

  constructor(private http: HttpClient) {}

  getUserMenu(): Observable<MenuItem[]> {
    return this.http.get<MenuItem[]>(this.apiUrl);
  }

  /** Role of the logged-in user, and whether they lead an active team. */
  getMyRole(): Observable<{ role: string | null; is_team_leader: boolean }> {
    return this.http.get<{ role: string | null; is_team_leader: boolean }>(environment.apiUrl + 'me/');
  }
  
}
