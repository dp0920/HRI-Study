from unittest import mock

import numpy as np
import pytest

from camera import IPhoneCamera, WebcamSource


def test_the_iphone_is_found_by_name():
    phone = IPhoneCamera(usb_names=["Hub", "Sam's iPhone"], camera_names=["FaceTime HD Camera", "Sam's iPhone Camera"])
    assert (phone.source, phone.name) == (1, "Sam's iPhone Camera")


def test_a_missing_iphone_says_what_to_fix():
    with pytest.raises(SystemExit, match="No iPhone found on USB"):
        IPhoneCamera(usb_names=["Hub"], camera_names=["FaceTime HD Camera"])


def test_webcam_opens_reads_and_releases():
    cap = mock.Mock()
    cap.isOpened.return_value = True
    cap.read.return_value = (True, np.zeros((2, 2, 3), np.uint8))
    with mock.patch("cv2.VideoCapture", return_value=cap):
        with WebcamSource(3) as webcam:
            assert webcam.get_frame().shape == (2, 2, 3)
    cap.release.assert_called_once()
