"""
Writes one material's enrichment (ItemMaster + its attributes + manufacturer references).

Moved unchanged out of ItemMasterDropdownAPIView.put (PUT im-dropdown/) so that the Team Leader approval of
a material change request (workflow app) saves through exactly the same code and validation as a direct save.
"""
from rest_framework import status

from library.models import ClassificationValue, ItemMaster
from library.serializers import ItemMasterSerializer


def mark_completed(item_master, classification_id):
    """Flag the item as enriched-complete: on its ClassificationValue when it has one,
    and always on the ItemMaster row (the only flag for source-only items)."""
    if classification_id:
        ClassificationValue.objects.filter(id=classification_id).update(isCompleted=True)
    ItemMaster.objects.filter(pk=item_master.pk).update(isCompleted=True)


def save_enrichment(enriched_data, enriched_mf_data, is_completed, user_id):
    """
    Create or update the enriched record. Returns (response data, HTTP status), as PUT im-dropdown/ answers.
    A new record that fails validation raises rest_framework ValidationError (as before).
    """
    enriched_data['manufacturerReferences'] = enriched_mf_data
    master_id = enriched_data.get('id')

    if master_id:
        try:
            instance = ItemMaster.objects.get(id=master_id)
        except ItemMaster.DoesNotExist:
            return {'error': 'ItemMaster not found for given id'}, status.HTTP_404_NOT_FOUND
        # Update existing record
        serializer = ItemMasterSerializer(instance, data=enriched_data, partial=True)
        serializer.attributes = enriched_data.get('attributes', [])
        serializer.manufacturerReferences = enriched_data.get('manufacturerReferences', [])
        if serializer.is_valid():
            serializer.save(modified_by=user_id)
            if is_completed:
                mark_completed(serializer.instance, enriched_data.get('classification'))
            return serializer.data, status.HTTP_200_OK
        return serializer.errors, status.HTTP_400_BAD_REQUEST

    # Create new record
    serializer = ItemMasterSerializer(data=enriched_data)
    serializer.is_valid(raise_exception=True)
    serializer.save(created_by=user_id, modified_by=user_id)
    if is_completed:
        mark_completed(serializer.instance, enriched_data.get('classification'))
    return serializer.data, status.HTTP_201_CREATED
