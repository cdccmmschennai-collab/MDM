"""Materials, manufacturer references and classes of Project 1101 (MM Auto Generate)."""
from rest_framework import serializers

from core.models import User
from library.models import (
    AttributeMaster, ClassMaster, DataSourceMaster, DisciplineMaster, ManufacturerDetails, ProjectMaterial,
    ProjectMaterialAttachment, ProjectMaterialAttribute, ProjectMaterialReference, ValueMaster,
)

REFERENCE_TEXTS = ('hers_number', 'manufacturer_part_number', 'oem_part_number', 'oem_model_number',
                   'oem_serial_number', 'drawing_number', 'position_number', 'tag_number', 'assembly_number',
                   'material_status')


class ReferenceSerializer(serializers.ModelSerializer):
    """Read only, with the keys of the Project 1100 manufacturer references."""
    material_number = serializers.CharField(source='material.material_code', read_only=True)
    manufacturer_code = serializers.CharField(source='manufacturer.manufacturer_code', read_only=True, default=None)
    manufacturer_number = serializers.CharField(source='manufacturer.manufacturer_code', read_only=True, default=None)

    class Meta:
        model = ProjectMaterialReference
        fields = ['id', 'material_number', *REFERENCE_TEXTS, 'manufacturer', 'manufacturer_code',
                  'manufacturer_name', 'manufacturer_number']
        read_only_fields = fields


class MaterialSearchSerializer(serializers.ModelSerializer):
    """Read only, with the keys of the Project 1100 item search results."""
    item_code = serializers.CharField(source='material_code', read_only=True)
    template_id = serializers.SerializerMethodField()
    class_name = serializers.CharField(source='class_master.shown_name', read_only=True)
    noun = serializers.IntegerField(source='class_master.noun_id', read_only=True)
    noun_details = serializers.SerializerMethodField()
    modifier1_details = serializers.SerializerMethodField()
    modifier2_details = serializers.SerializerMethodField()
    modifier3_details = serializers.SerializerMethodField()
    # not entered in Project 1101 (only on materials saved before): the keys stay, empty
    uom_code = serializers.CharField(source='uom.uom_code', read_only=True, default=None)
    uom_description = serializers.CharField(source='uom.uom_description', read_only=True, default=None)
    discipline_discipline = serializers.CharField(source='discipline.discipline', read_only=True)
    material_group_description = serializers.CharField(source='material_group.material_desc', read_only=True, default=None)
    material_group_code = serializers.CharField(source='material_group.material_group_id', read_only=True, default=None)

    class Meta:
        model = ProjectMaterial
        fields = ['id', 'item_code', 'template_id', 'class_name', 'noun', 'noun_details', 'modifier1_details',
                  'modifier2_details', 'modifier3_details', 'short_desc', 'company_code', 'part_number',
                  'basic_text', 'internal_comments', 'inspection_text', 'po_text', 'uom_code', 'uom_description',
                  'discipline_discipline', 'material_group_description', 'material_group_code']
        read_only_fields = fields

    def get_template_id(self, obj):
        if not hasattr(self, '_templates'):        # one query for the whole page
            from library.services.class_master import templates_by_combo
            self._templates = templates_by_combo()
        return self._templates.get(obj.class_master.combo_key)

    def get_noun_details(self, obj):
        return {'id': obj.class_master.noun_id, 'noun_name': obj.class_master.noun.noun_name}

    @staticmethod
    def _modifier(m):
        return {'id': m.id, 'modifier_name': m.modifier_name} if m else None

    def get_modifier1_details(self, obj):
        return self._modifier(obj.class_master.modifier1)

    def get_modifier2_details(self, obj):
        return self._modifier(obj.class_master.modifier2)

    def get_modifier3_details(self, obj):
        return self._modifier(obj.class_master.modifier3)


class MaterialAttributeSerializer(serializers.ModelSerializer):
    attribute = serializers.PrimaryKeyRelatedField(queryset=AttributeMaster.objects.all())
    value = serializers.PrimaryKeyRelatedField(queryset=ValueMaster.objects.all(), allow_null=True, required=False)
    value_text = serializers.CharField(max_length=100, allow_blank=True, required=False, default='')
    datasource = serializers.PrimaryKeyRelatedField(queryset=DataSourceMaster.objects.all(), allow_null=True,
                                                    required=False)
    data_url = serializers.CharField(max_length=2000, allow_blank=True, required=False, default='')

    class Meta:
        model = ProjectMaterialAttribute
        fields = ['id', 'attribute', 'attribute_name', 'value', 'value_text', 'datasource', 'data_url', 'mandatory',
                  'sequence_number']
        read_only_fields = ['id', 'attribute_name', 'mandatory', 'sequence_number']

    def validate(self, data):
        text = data.get('value_text')
        if not data.get('value') and text:      # typed exactly as in Value Master: the same as picking it
            data['value'] = ValueMaster.objects.filter(
                item_value_description__in={text, text.upper()}).order_by('id').first()
        if data.get('value'):                   # its text, whatever was sent
            data['value_text'] = data['value'].item_value_description
        return data


class MaterialReferenceSerializer(serializers.ModelSerializer):
    manufacturer = serializers.PrimaryKeyRelatedField(queryset=ManufacturerDetails.objects.all(), allow_null=True,
                                                      required=False)
    manufacturer_name = serializers.CharField(max_length=200, allow_blank=True, required=False, default='')
    manufacturer_code = serializers.CharField(source='manufacturer.manufacturer_code', read_only=True, default=None)

    class Meta:
        model = ProjectMaterialReference
        fields = ['id', 'manufacturer', 'manufacturer_name', 'manufacturer_code', *REFERENCE_TEXTS]
        read_only_fields = ['id', 'hers_number']        # generated (services/hers_numbers.py)

    def validate(self, data):
        name = data.get('manufacturer_name')
        if not data.get('manufacturer') and name:
            data['manufacturer'] = ManufacturerDetails.objects.filter(
                manufacturer_name__in={name, name.upper()}).order_by('id').first()
        if data.get('manufacturer'):
            data['manufacturer_name'] = data['manufacturer'].manufacturer_name
        if not data.get('manufacturer_name'):
            raise serializers.ValidationError('Manufacturer Name is required for every manufacturer.')
        if not data.get('manufacturer_part_number'):
            raise serializers.ValidationError('Manufacturer Part Number is required for every manufacturer.')
        return data


class ProjectMaterialSerializer(serializers.ModelSerializer):
    """
    One material with its attributes and references. Material Code, Short Description and PO Text are never taken from
    the client. A draft needs a Class only; context 'submit', or a material that has its code, needs everything.
    """
    class_master = serializers.PrimaryKeyRelatedField(queryset=ClassMaster.objects.all())
    discipline = serializers.PrimaryKeyRelatedField(queryset=DisciplineMaster.objects.all(), allow_null=True,
                                                    required=False)
    attributes = MaterialAttributeSerializer(many=True, required=False)
    references = MaterialReferenceSerializer(many=True, required=False)
    class_name = serializers.CharField(source='class_master.shown_name', read_only=True)
    modified_by_username = serializers.SerializerMethodField()
    approval = serializers.SerializerMethodField()

    class Meta:
        model = ProjectMaterial
        fields = ['id', 'material_code', 'approval', 'submitted_date', 'class_master', 'class_name', 'discipline', 'short_desc',
                  'po_text', 'basic_text', 'internal_comments', 'inspection_text', 'attributes', 'references',
                  'created_date', 'modified_date', 'modified_by_username']
        read_only_fields = ['id', 'material_code', 'submitted_date', 'short_desc', 'po_text', 'created_date',
                            'modified_date']

    def get_modified_by_username(self, obj):
        return User.objects.filter(pk=obj.modified_by).values_list('username', flat=True).first()

    def get_approval(self, obj):
        """Stage of the approval, and what the user of the request may do with the material."""
        from workflow.project_materials import state
        return state(self.context['request'].user, obj)

    def validate(self, data):
        from library.services.class_master import class_attributes, visible_classes
        cls = data['class_master']
        same_class = self.instance is not None and self.instance.class_master_id == cls.pk
        if not same_class and not visible_classes().filter(pk=cls.pk).exists():
            raise serializers.ValidationError({'class_master': 'This class is not available any more.'})

        complete = self.context.get('submit') or (self.instance is not None and self.instance.material_code)
        if complete and not data.get('discipline'):
            raise serializers.ValidationError({'discipline': 'Discipline is required.'})

        attributes = data.get('attributes', [])
        ids = [a['attribute'].pk for a in attributes]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError({'attributes': 'Each attribute can be used only once.'})
        filled = {a['attribute'].pk for a in attributes if a.get('value_text')}
        mandatory = {a['attribute']: a['attribute_name'] for a in class_attributes(cls) if a['mandatory']}
        missing = [name for pk, name in mandatory.items() if pk not in filled]
        if complete and missing:
            raise serializers.ValidationError({'attributes': 'Mandatory attributes are missing: ' + ', '.join(missing)})
        for a in attributes:
            a['mandatory'] = a['attribute'].pk in mandatory
        return data


class TextPreviewSerializer(serializers.Serializer):
    """What the generated texts are made of, while the user is still typing."""
    class_master = serializers.PrimaryKeyRelatedField(queryset=ClassMaster.objects.all(), allow_null=True, required=False)
    attributes = MaterialAttributeSerializer(many=True, required=False)
    references = MaterialReferenceSerializer(many=True, required=False)


class ProjectMaterialAttachmentSerializer(serializers.ModelSerializer):
    created_by_username = serializers.SerializerMethodField()

    class Meta:
        model = ProjectMaterialAttachment
        fields = ['id', 'file_name', 'file_type', 'file_size', 'created_date', 'created_by_username']
        read_only_fields = fields

    def get_created_by_username(self, obj):
        return User.objects.filter(pk=obj.created_by).values_list('username', flat=True).first()


class ProjectMaterialListSerializer(serializers.ModelSerializer):
    """Rows of workflow.project_work.materials(); context 'requests': their latest requests by id, 'visible': the ids of
    those the user may open."""
    status_code = serializers.CharField(source='stage', read_only=True)
    status = serializers.SerializerMethodField()
    submitted_at = serializers.DateTimeField(source='sent_at', read_only=True)
    class_name = serializers.CharField(source='class_master.shown_name', read_only=True)
    discipline_name = serializers.CharField(source='discipline.discipline', read_only=True, default=None)
    modified_by_username = serializers.CharField(read_only=True)

    class Meta:
        model = ProjectMaterial
        fields = ['id', 'material_code', 'status', 'status_code', 'short_desc', 'class_name', 'discipline_name',
                  'created_date', 'modified_date', 'modified_by_username', 'submitted_at']

    def get_status(self, obj):
        from workflow.models import MaterialChangeRequest
        return dict(MaterialChangeRequest.STATUS_CHOICES)[obj.stage]

    def to_representation(self, obj):
        """With the last decision: who approved or returned it, when and why."""
        from workflow.serializers import MyRequestSerializer
        req = self.context['requests'].get(obj.last_request)
        decision = MyRequestSerializer(req).data if req else {}
        return {**super().to_representation(obj),
                **{f: decision.get(f) or '' for f in ('remarks', 'reviewer_name', 'reviewer_role', 'employee_name')},
                'decided_at': decision.get('decided_at'),
                'request': obj.last_request if obj.last_request in self.context['visible'] else None}


class ProjectClassSerializer(serializers.ModelSerializer):
    """Class page: name shown in the project, code, and the Noun / Modifiers behind it."""
    class_name = serializers.CharField(source='shown_name', read_only=True)
    noun_name = serializers.CharField(source='noun.noun_name', read_only=True)
    modifier1_name = serializers.CharField(source='modifier1.modifier_name', read_only=True, default=None)
    modifier2_name = serializers.CharField(source='modifier2.modifier_name', read_only=True, default=None)
    modifier3_name = serializers.CharField(source='modifier3.modifier_name', read_only=True, default=None)
    # False: the Noun / Modifiers belong to a Classification Master template of Project 1100; only the name may change
    can_edit_combination = serializers.SerializerMethodField()

    class Meta:
        model = ClassMaster
        fields = ['id', 'class_code', 'class_name', 'noun', 'noun_name', 'modifier1', 'modifier1_name', 'modifier2',
                  'modifier2_name', 'modifier3', 'modifier3_name', 'can_edit_combination']

    def get_can_edit_combination(self, obj):
        return obj.is_manual and not obj.is_active
