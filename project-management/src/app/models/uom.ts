interface UomMaster {
  id?: number;
  uom_code: string;
  uom_description: string;
}


interface AttributeMaster {
  id?: number;
  attribute_value: string;  
}

interface AttributeValuesModel {
  id?: number;
  attribute_units: string;  
  attribute_description?: string;
}

interface ManufacturerProfileModel {
  id?: number;
  manufacturer_profile_ref: string;  
}

interface ManufacturerDetailsModel {
  id?: number;
  manufacturer_code: string;  
  manufacturer_name: string;  
  /** optional, for part number verification: manufacturer's domain and site search URL with {mpn} */
  website?: string;
  product_search_url?: string;
}

interface DisciplineModel {
  id?: number;
  discipline: string;  
  discipline_code?: string;   // Project 1101 only
}

interface ItemCategoryModel {
  id?: number;
  item_category: string;  
}

interface ValueModel {
  id?: number;
  item_value_description: string;  
  item_value_abbreviation: string;  
  material_count?: number;   // Material Numbers with this value (attribute-value-counts only)
}

interface ManufacturerReferenceDetailsModel {
  id?: number;
  hers_number: string;
  material_number: string | null; // corresponds to DecimalField
  manufacturer: number; // Assuming you reference by manufacturer ID
  manufacturer_part_number: string;
  oem_part_number?: string | null;
  oem_model_number?: string | null;
  oem_serial_number?: string | null;
  drawing_number?: string | null;
  position_number?: string | null;
  tag_number?: string | null;
  assembly_number?: string | null;
  material_status?: string | null;
  uuid?:number;
}

interface NounMaster {
  id?: number;  
  noun_name: string;
}

interface ModifierMaster {
  id?: number;
  modifier_name: string;  
}


interface ProjectConfigModel {
  id?: number;
  project_code: string;
  client_name: string;        
  no_of_user: string;
  coding_logic: string;
  type_of_logic: string;
  short_desc_delimiter: string;
  nm_code_length: number;
  seq_code_prefix: number;
  remarks?: string | null;
}

interface TemplateMasterModel {
  id?: number;                 
  template_id: number;
  item_code?: string | null;

  noun: number | NounMaster;   

  modifier1?: number | ModifierMaster | null;
  modifier2?: number | ModifierMaster | null;
  modifier3?: number | ModifierMaster | null;

  attributes?: TemplateAttributeModel[];
  item_source_details?: ItemSourceModel;
  manufacturer_reference?: ManufacturerReferenceDetailsModel;
}

interface TemplateAttributeModel {
  id?: number;

  template: number | TemplateMasterModel;
  attribute: number | AttributeMaster;
  attributeName?: string;
  attribute_details?: { id: number; attribute_value: string };

  value?: number | ValueModel;
  valueName?: string;

  sequence_number: number;
  mandatory: boolean;
  shortdescind: boolean;
  header: boolean;

  classid?: string | null;
  abbreviation?: string | null;
  value_id?: number;

}

interface genericModel {
  id: string;
  label: string;
  template_id?:string
}


interface MaterialGroupModel {
  id?: number;
  material_group_id: string;  
  material_desc?: string;
}

interface ItemSourceModel {
  id?: number;  // optional for new items
  material_code: string;
  short_desc: string;
  
  // Foreign keys
  uom: number;              // ID of UomMaster
  discipline: number;       // ID of DisciplineMaster
  material_group: number;   // ID of MaterialGroup
  classification_template: string;  // ID of ClassificationMaster
  enriched_template: string;        // ID of ClassificationMaster

  // Optional display fields for readability (from serializer)
  uom_code?: string;
  discipline_code?: string;
  material_group_code?: string;
  classification_template_code?: string;
  enriched_template_code?: string;

  company_code: string;

  basic_text: string;
  internal_comments: string;
  inspection_text: string;
  po_text: string;
}

interface ItemMasterModel {
  id?: number;                 
  template_id: number;
  item_code?: string | null;

  noun: number | NounMaster;   

  modifier1?: number | ModifierMaster | null;
  modifier2?: number | ModifierMaster | null;
  modifier3?: number | ModifierMaster | null;

  attributes?: TemplateAttributeModel[];
  item_source_details?: ItemSourceModel;
  manufacturer_reference?: ManufacturerReferenceDetailsModel;

  basic_text: string;
  internal_comments: string;
  inspection_text: string;
  po_text: string;

    // Foreign keys
  uom: number;              // ID of UomMaster
  discipline: number;       // ID of DisciplineMaster
  material_group: number;   // ID of MaterialGroup
  classification_template: string;  // ID of ClassificationMaster  

  short_desc: string;
  company_code: string;

  classification?: number;

  created_by_username?: string;
  modified_by_username?: string;
  created_date?: string;
  modified_date?: string;
}


interface itemMasterFullDataModel {
  classification_data?: TemplateMasterModel;
  classification_mf_data?: ManufacturerReferenceDetailsModel[];
  enriched_data:ItemMasterModel;
  enriched_mf_data:ManufacturerReferenceDetailsModel[];
  isenrichedCompleted:boolean

} 

interface DatasourceMaster {
  id?: number;
  dataSource_value: string;  
}