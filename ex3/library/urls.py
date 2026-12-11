from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import AttributeVerifyAPIView, MpnConfirmAPIView, MpnVerifyAPIView, MpnVerifyHistoryAPIView
from .edit_lock import MaterialEditLockAPIView
from .views import ClassDropdownAPIView, ItemMasterAttachmentAPIView
from .views import AttributeDuplicateReportExcelExport, AttributeDuplicateReportView, AttributeMasterViewSet, ClassificationMasterDropdownAPIView, ClassificationMasterViewSet, ClassCompletionExcelExport, ClassCompletionView, ClassificationValueDropdownAPIView, ClassificationValueViewSet, ClearUploadFilesView, DataSourceMasterViewSet, DisciplineMasterViewSet,DownloadTemplate, DynamicItemAdvancedSearch, ExactDuplicateReportExcelExport, ExactDuplicateReportView, ItemAdvancedSearchExcelExport, ItemSearchExcelExport, ManufacturerSearchExcelExport, DynamicItemFuzzySearch, ItemCategoryMasterViewSet, ItemMasterAttributeValuesAPIView, ItemMasterDropdownAPIView, ItemMasterViewSet, ItemSourceViewSet, LongTextSearch, LongTextSearchExcelExport, ManufacturerDetailsViewSet, ManufacturerProfileViewSet, ManufacturerReferenceDetailsViewSet, MaterialGroupViewSet, ModifierMasterViewSet, NounMasterViewSet, PlaceholderReportExcelExport, PlaceholderReportView, ProjectConfigurationViewSet, ReportExcelExport, ReportView, SourceGapReportExcelExport, SourceGapReportView, StartDownloadData, TemplateMasterView, UniversalSearch, UploadJobStatusView,UploadTemplate , UomMaster1ViewSet, UomViewSet , ValueAdditionReportExcelExport, ValueAdditionReportView,AttributeValuesUnitsViewSet, ValueMasterViewSet, downloadDetailReportView, dynamic_fuzzy_search, dynamic_fuzzy_search_v1, dynamic_fuzzy_search_v2, dynamic_fuzzy_search_v3

router = DefaultRouter()
# router.register(r'books', BookViewSet)
# router.register(r'students', StudentViewSet)
router.register(r'uoms', UomViewSet)
router.register(r'uom-master-1', UomMaster1ViewSet, basename='uom-master-1')
router.register(r'attributes', AttributeMasterViewSet)
router.register(r'attributevalues', AttributeValuesUnitsViewSet)
router.register(r'manufacturer-details', ManufacturerDetailsViewSet)
router.register(r'manufacturer-profile', ManufacturerProfileViewSet)
router.register(r'discipline', DisciplineMasterViewSet)
router.register(r'item-category', ItemCategoryMasterViewSet)
router.register(r'value-master', ValueMasterViewSet)
router.register(r'manufacturer-reference', ManufacturerReferenceDetailsViewSet)
router.register(r'project-configuration', ProjectConfigurationViewSet)
router.register(r'noun-master', NounMasterViewSet)
router.register(r'modifier-master', ModifierMasterViewSet)
router.register(r'template-master', TemplateMasterView)
router.register(r'classification-value', ClassificationValueViewSet)
router.register(r'classification-master', ClassificationMasterViewSet)
router.register(r'material-group', MaterialGroupViewSet)
router.register(r'item-source', ItemSourceViewSet)
router.register(r'item-master', ItemMasterViewSet)
router.register(r'data-source', DataSourceMasterViewSet)


urlpatterns = [
    path("downloadtemplate/", DownloadTemplate.as_view()),   
    path("uploadtemplate/", UploadTemplate.as_view()), 
    path('job-status/<str:job_id>/', UploadJobStatusView.as_view()),
    path('downloadDetailsReport/<str:job_id>/', downloadDetailReportView.as_view()),
    path('celearup-temp-uploads/', ClearUploadFilesView.as_view()),
    path('cv-dropdown/', ClassificationValueDropdownAPIView.as_view()),
    path('cm-dropdown/', ClassificationMasterDropdownAPIView.as_view()),
    path('im-dropdown/', ItemMasterDropdownAPIView.as_view()),
    path('im-attribute-values/', ItemMasterAttributeValuesAPIView.as_view()),
    path('mpn-verify/', MpnVerifyAPIView.as_view()),
    path('mpn-verify/history/', MpnVerifyHistoryAPIView.as_view()),
    path('mpn-verify/confirm/', MpnConfirmAPIView.as_view()),
    path('attribute-verify/', AttributeVerifyAPIView.as_view()),
    path('class-dropdown/', ClassDropdownAPIView.as_view()),
    path('item-edit-lock/', MaterialEditLockAPIView.as_view()),
    path('item-edit-lock/release/', MaterialEditLockAPIView.as_view(), {'action': 'release'}),
    path('item-master-attachments/', ItemMasterAttachmentAPIView.as_view()),
    path('item-master-attachments/<int:pk>/', ItemMasterAttachmentAPIView.as_view()),
    path('item-master-attachments/<int:pk>/download/', ItemMasterAttachmentAPIView.as_view(), {'download': True}),
    path('start-download/', StartDownloadData.as_view()),    
    path('search/', UniversalSearch.as_view()),
    path('search/item-export/', ItemSearchExcelExport.as_view()),
    path('search/manufacturer-export/', ManufacturerSearchExcelExport.as_view()),
    path('item-advanced-search/', DynamicItemAdvancedSearch.as_view()),
    path('item-advanced-search/export/', ItemAdvancedSearchExcelExport.as_view()),
    path('long-text-search/', LongTextSearch.as_view()),
    path('long-text-search/export/', LongTextSearchExcelExport.as_view()),
    path('report/', ReportView.as_view()),
    path('report/export/', ReportExcelExport.as_view()),
    path('report/class-completion/', ClassCompletionView.as_view()),
    path('report/class-completion/export/', ClassCompletionExcelExport.as_view()),
    path('report/placeholder/', PlaceholderReportView.as_view()),
    path('report/placeholder/export/', PlaceholderReportExcelExport.as_view()),
    path('report/source-gap/', SourceGapReportView.as_view()),
    path('report/source-gap/export/', SourceGapReportExcelExport.as_view()),
    path('report/exact-duplicate/', ExactDuplicateReportView.as_view()),
    path('report/exact-duplicate/export/', ExactDuplicateReportExcelExport.as_view()),
    path('report/attribute-duplicate/', AttributeDuplicateReportView.as_view()),
    path('report/attribute-duplicate/export/', AttributeDuplicateReportExcelExport.as_view()),
    path('report/value-addition/', ValueAdditionReportView.as_view()),
    path('report/value-addition/export/', ValueAdditionReportExcelExport.as_view()),
]

urlpatterns += router.urls