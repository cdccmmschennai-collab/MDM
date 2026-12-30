/** One Workflow screen shown as a card. */
export interface CardConfig {
  route: string;      // core_page.route of the screen (also its URL)
  icon: string;       // same PrimeIcon as the screen's own header
  subtitle: string;
}

export interface SectionConfig {
  title: string;
  cards: CardConfig[];
}

/**
 * The Workflow screens, by section, in display order. Card titles come from the backend menu (the screen's own
 * name); only screens the user's role can view are shown, and a section with none of them is hidden.
 * Keep the routes in step with the Workflow group in menu-groups.ts and the 'workflow' route's viewIfAny.
 */
export const WORKFLOW_SECTIONS: SectionConfig[] = [
  {
    title: 'My Work',
    cards: [
      { route: 'my-requests', icon: 'pi pi-inbox', subtitle: 'Your drafts and change requests sent for approval' },
    ],
  },
  {
    title: 'Team Leader',
    cards: [
      { route: 'tl-dashboard', icon: 'pi pi-check-square', subtitle: "Review, approve or reject your team's requests" },
      { route: 'class-assignment', icon: 'pi pi-th-large', subtitle: "Assign your discipline's classes to your team" },
      { route: 'team-management', icon: 'pi pi-sitemap', subtitle: 'Teams, team leaders and members' },
    ],
  },
  {
    title: 'Project Manager',
    cards: [
      { route: 'pm-dashboard', icon: 'pi pi-verified', subtitle: 'Final approval of the requests the Team Leaders approved' },
    ],
  },
  {
    title: 'Audit & History',
    cards: [
      { route: 'workflow-history', icon: 'pi pi-history', subtitle: 'Every submission and decision, by date' },
      { route: 'user-history', icon: 'pi pi-users', subtitle: 'Logins, daily target, work done and hours, by user' },
    ],
  },
];
